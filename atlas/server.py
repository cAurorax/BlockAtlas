"""Block Atlas full-stack course demo."""
import io, json, os, re, secrets, time, zipfile, urllib.request
from pathlib import Path
from fastapi import Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .conversation import interpret_online
from .recommendations import select_mods
from .resources import preview
from .providers import CatalogService, ModrinthProvider
from . import postpacks, ai_settings, worlds
ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent
os.environ.setdefault("ATLAS_SERVICE_ONLY", "1")
from backend.main import create_app
from backend.security import hash_password, now
from typing import Literal
class Import(BaseModel):
    link:str=Field(min_length=1,max_length=250)
class QuickAdd(BaseModel):
    slug:str=Field(min_length=1,max_length=250)
class Action(BaseModel):
    op:Literal["add","remove","lock","unlock","undo","chat","recommend","choose"]
    request_id:str | None=Field(default=None,min_length=1,max_length=80)
    value:str=Field(default="",max_length=400)
def fail(msg):raise HTTPException(422,msg)

def install(app, db, current, admin, get_post):
    with db.connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS resources(slug TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS pack_requests(uid INTEGER REFERENCES users(id) ON DELETE CASCADE, request_id TEXT, op TEXT, value TEXT, PRIMARY KEY(uid,request_id));
        CREATE TABLE IF NOT EXISTS drafts(uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS bundles(code TEXT PRIMARY KEY,data TEXT NOT NULL,until INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS links(pid INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,slug TEXT,sec INTEGER);
        CREATE TABLE IF NOT EXISTS post_markers(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pid INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            sec INTEGER NOT NULL,
            slug TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            box TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_post_markers_pid ON post_markers(pid, sec, id);
        """)
        marker_cols = {r[1] for r in c.execute("PRAGMA table_info(post_markers)").fetchall()}
        if "box" not in marker_cols:
            c.execute("ALTER TABLE post_markers ADD COLUMN box TEXT NOT NULL DEFAULT ''")
        catalog=json.loads((BASE/'mc-demo/catalog.js').read_text('utf-8-sig').split(' = ',1)[1].strip().rstrip(';'))
        info=json.loads((ROOT/'sources.json').read_text('utf-8-sig'))
        for k,v in catalog.items():
            v.update(slug=k,**info[k]);c.execute('INSERT OR IGNORE INTO resources VALUES(?,?)',(k,json.dumps(v)))
            # 内置资源的展示元数据（图标/简介）跟随仓库更新，但不覆盖玩家自己导入的资源
            row=c.execute('SELECT data FROM resources WHERE slug=?',(k,)).fetchone()
            if row:
                stored=json.loads(row[0])
                if stored.get('icon','').startswith('http') and v.get('icon','').startswith('/static/'):
                    stored['icon']=v['icon']
                    c.execute('UPDATE resources SET data=? WHERE slug=?',(json.dumps(stored),k))
    from .feedback import install as feedback
    feedback(app,db,current,admin,get_post)
    from .vision import install as vision
    from .admin_extra import install as moderation
    ai_settings.install(app,db,current,admin)
    vision(app,db,current); moderation(app,db,admin)
    def allmods(c):return {k:json.loads(v) for k,v in c.execute("SELECT slug,data FROM resources")}
    def draft(c,u):
        r=c.execute("SELECT data FROM drafts WHERE uid=?",(u['id'],)).fetchone()
        return json.loads(r[0]) if r else dict(mods=['fabric-api','sodium'],locks=[],history=[],last='初始轻量生存包',messages=[])
    worlds.install(app, db, current, draft)
    postpacks.install(app,db,current,get_post,allmods,draft)

    def merge_shared(c,u,slugs,label):
        """Merge a friend's shared pack into my draft: same rules as the workbench."""
        s=draft(c,u);cat=allmods(c);mods=list(s['mods']);locks=list(s['locks']);changes=[]
        for slug in slugs:
            if slug in cat and slug not in mods:
                mods.append(slug);changes.append('加入 '+cat[slug]['title'])
        for k in list(mods):
            if k not in cat:continue
            for dep in cat[k]['required']:
                if dep in cat and dep not in mods:
                    mods.append(dep);changes.append('补齐依赖 '+cat[dep]['title'])
        for k in mods:
            if k not in cat:continue
            for other in cat[k].get('conflicts',[]) or []:
                if other in mods:
                    fail(cat[k]['title']+' 与 '+cat[other]['title']+' 冲突，无法直接并入')
        if changes:
            s['history']=(s['history']+[[s['mods'],s['locks']]])[-30:]
            origin={'label':label,'mods':list(dict.fromkeys(slugs))}
            s.update(mods=mods,locks=locks,origin=origin,last='并入「'+label+'」：'+'；'.join(changes[:4]))
        else:
            s.update(last='好友分享的组件都已在草稿中')
        c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)",(u['id'],json.dumps(s)))
        return {'mods':s['mods'],'locks':s['locks'],'last':s['last'],'added':changes}

    from .conflicts import install as conflict_graph
    from .chat import install as friend_chat
    from . import notifications, pack_health, pack_presets, profiles, shaders, shaderpacks
    conflict_graph(app,db,current,allmods,draft)
    friend_chat(app,db,current,allmods,draft,merge_shared)
    pack_presets.install(app,db,current,allmods,draft)
    pack_health.install(app,db,current,allmods,draft)
    notifications.install(app,db,current)
    profiles.install(app,db,current,app.state.uploads)
    shaders.install(app,db,current)
    app.state.shader_catalog = shaders.catalog
    shaderpacks.install(app,db,current,draft,shaders.catalog)
    from .stories import install as story_catalog
    story_catalog(app,db,current)

    def link_save(c,p,b):
        raw_markers=list(getattr(b,'mod_markers',None) or [])
        c.execute("DELETE FROM post_markers WHERE pid=?",(p,))
        if raw_markers:
            dedup=[]
            seen=set()
            for idx,m in enumerate(raw_markers):
                if not c.execute("SELECT 1 FROM resources WHERE slug=?",(m.mod_slug,)).fetchone():
                    fail('关联的资源不存在')
                key=(int(m.second),m.mod_slug)
                if key in seen:
                    continue
                seen.add(key)
                box_val = getattr(m, 'box', None)
                box_json = json.dumps(box_val) if box_val else ''
                dedup.append((int(m.second),idx,m.mod_slug,(m.label or '').strip()[:40],box_json))
            dedup.sort(key=lambda x:(x[0],x[1]))
            c.executemany(
                "INSERT INTO post_markers(pid,sec,slug,label,box) VALUES(?,?,?,?,?)",
                [(p,sec,slug,label,box_json) for sec,_,slug,label,box_json in dedup],
            )
            c.execute("INSERT OR REPLACE INTO links VALUES(?,?,?)",(p,dedup[0][2],dedup[0][0]))
        elif b.mod_slug:
            if not c.execute("SELECT 1 FROM resources WHERE slug=?",(b.mod_slug,)).fetchone():fail('关联的资源不存在')
            c.execute("INSERT OR REPLACE INTO links VALUES(?,?,?)",(p,b.mod_slug,b.effect_second))
            c.execute("INSERT INTO post_markers(pid,sec,slug,label,box) VALUES(?,?,?,'','')",(p,b.effect_second,b.mod_slug))
        else:
            c.execute("INSERT OR REPLACE INTO links VALUES(?,?,?)",(p,'',0))
        if b.attach_pack:
            uid=c.execute("SELECT user_id FROM posts WHERE id=?",(p,)).fetchone()[0]
            postpacks.publish(c,p,draft(c,{"id":uid}),allmods(c))
    def link_read(c,p):
        rows=c.execute("SELECT sec,slug,label,box FROM post_markers WHERE pid=? ORDER BY sec ASC,id ASC",(p,)).fetchall()
        r=c.execute("SELECT slug,sec FROM links WHERE pid=?",(p,)).fetchone()
        if not rows and r and r[0]:
            rows=[(int(r[1] or 0),r[0],'','')]
        cat={k:json.loads(v) for k,v in c.execute("SELECT slug,data FROM resources")}
        markers=[]
        for sec,slug,label,raw_box in rows:
            res=cat.get(slug) or {}
            title=res.get('title') or slug
            parsed_box=None
            if raw_box:
                try:
                    cand=json.loads(raw_box)
                    if isinstance(cand,list) and len(cand)==4:
                        parsed_box=[float(v) for v in cand]
                except (ValueError,TypeError):
                    parsed_box=None
            markers.append({
                "second": int(sec),
                "mod_slug": slug,
                "label": label or title,
                "title": title,
                "description": res.get('description',''),
                "icon": res.get('icon',''),
                "version": res.get('version',''),
                "required": res.get('required',[]),
                "box": parsed_box,
            })
        primary_slug=markers[0]["mod_slug"] if markers else (r[0] if r else "")
        primary_sec=markers[0]["second"] if markers else (int(r[1] or 0) if r else 0)
        return {"mod_slug":primary_slug, "effect_second":primary_sec, "mod_markers":markers, "pack":postpacks.summary(c,p)}
    app.state.link_read=link_read;app.state.link_save=link_save
    app.state.catalog_service=CatalogService(ModrinthProvider())
    @app.get('/api/library')
    def library(u=Depends(current)):
        with db.connect() as c:return list(allmods(c).values())
    @app.get('/api/library/search')
    def library_search(q:str=Query(default='',max_length=120), category:str=Query(default='',max_length=40), limit:int=Query(default=12,ge=1,le=20), offset:int=Query(default=0,ge=0,le=100000), u=Depends(current)):
        with db.connect() as c:return app.state.catalog_service.search_online(c,q,limit,category,offset)
    @app.post('/api/library/preview')
    def peek(b:Import,u=Depends(current)):
        with db.connect() as c:return preview(b.link,allmods(c))
    @app.post('/api/library/import')
    def add(b:Import,u=Depends(current)):
        with db.connect() as c:target,newly=app.state.catalog_service.ensure_cached(c,b.link)
        with db.connect() as c:app.state.catalog_service.save_entries(c,newly);return target
    @app.post('/api/library/quick-add')
    def quick_add(b:QuickAdd,u=Depends(current)):
        with db.connect() as c:
            s=draft(c,u);cat={**allmods(c),**s.get('pins',{})};before=json.dumps(s)
            target,newly=app.state.catalog_service.ensure_cached(c,b.slug)
        for item in newly:cat.setdefault(item['slug'],item)
        mods=s['mods'].copy();locks=s['locks'].copy();changes=[]
        k=target['slug']
        if k not in mods:
            mods.append(k);changes.append('联网加入 '+target['title'])
            for item_slug in mods:
                for dep in cat[item_slug]['required']:
                    if dep not in mods:mods.append(dep);changes.append('补齐依赖 '+dep)
                if set(cat[item_slug].get('conflicts',[]))&set(mods):fail(cat[item_slug]['title']+' 有已声明的冲突')
            s['history']=(s['history']+[[s['mods'],s['locks']]])[-30:]
        auto_deps=[x['title'] for x in newly if x['slug']!=target['slug']]
        if changes and auto_deps:s.update(mods=mods,locks=locks,last='；'.join(changes))
        elif changes:s.update(mods=mods,locks=locks,last='联网加入 '+target['title'])
        else:s.update(last=target['title']+' 已在草稿中')
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if newly:app.state.catalog_service.save_entries(c,newly)
            if json.dumps(draft(c,u))!=before:raise HTTPException(409,'另一端刚刚修改了草稿，请刷新重试')
            c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)",(u['id'],json.dumps(s)))
            return postpacks.with_diff(s)|{'online':ai_settings.player_config(db,'text',u['id']).enabled,'added':target['title'],'auto_deps':auto_deps}
    @app.get('/api/pack')
    def pack(u=Depends(current)):
        with db.connect() as c:return postpacks.with_diff(draft(c,u))|{'online':ai_settings.player_config(db,'text',u['id']).enabled}
    @app.post('/api/pack/action')
    def action(b:Action,u=Depends(current)):
        def replay(connection):
            if not b.request_id:
                return False
            record = connection.execute("SELECT op,value FROM pack_requests WHERE uid=? AND request_id=?",
                                        (u["id"], b.request_id)).fetchone()
            if record and tuple(record) != (b.op, b.value):
                raise HTTPException(409, "此请求编号已用于其他操作")
            return bool(record)
        with db.connect() as c:
            if replay(c):
                return draft(c,u)
            s=draft(c,u);cat={**allmods(c),**s.get('pins',{})};before=json.dumps(s);ops=[(b.op,b.value)]
        cfg = None
        if b.op in ("chat", "recommend"):
            cfg = ai_settings.player_config(db, "text", u["id"])
            if b.op == "recommend" and not cfg.enabled:
                fail("推荐功能需要启用文本模型")
            if cfg.enabled:
                ops, limit = interpret_online(b.value, cat, s, cfg, recommend_only=b.op == "recommend")
            else:
                ops = interpret_offline(b.value, cat)
        pending_cache = []
        online_notes = {}
        reply = ""
        listed = False
        resolved_ops = []
        service = app.state.catalog_service
        for op, value in ops:
            if op == "reply":
                reply = value
                continue
            if op == "choose":
                shown = s.get("recommendations", [s["recommendation"]] if s.get("recommendation") else [])
                if not any(item["slug"] == value for item in shown):
                    fail("推荐列表已更新，请重新选择")
                with db.connect() as c:
                    target, newly = service.ensure_cached(c, value)
                for item in newly:
                    if item["slug"] not in cat:
                        cat[item["slug"]] = item
                        pending_cache.append(item)
                resolved_ops.append(("add", target["slug"]))
                continue
            if op not in ("search_add", "recommend"):
                resolved_ops.append((op, value))
                continue
            if op == "recommend" and len(ops) != 1:
                fail("请将推荐和改包分为两次发送")
            if not value.strip() or len(value) > 120:
                fail("搜索关键词无效，请重新描述玩法")
            if cfg.enabled:
                matches, scope = select_mods(service.provider, cfg, b.value, value, cat, s, limit,
                                             check_current_pack=len(ops) == 1)
                no_match = "本轮没有找到有资料支持且兼容的 Mod。" + scope
                if op == "recommend":
                    cards = [{"slug": item["slug"], "title": item["title"], "reason": reason,
                              "description": item.get("description", "")[:800]} for item, _, reason in matches]
                    listed = bool(cards)
                    s["recommendations"] = cards
                    s.pop("recommendation", None)
                    if cards:
                        s["recommendation"] = cards[0]
                    reply = "\n".join(f"{n}. {card['title']}：{card['reason']}"
                                      for n, card in enumerate(cards, 1)) + scope if cards else no_match
                    continue
                if not matches:
                    fail(no_match)
                target, newly, reason = matches[0]
            else:
                with db.connect() as c:
                    target, newly = service.search_and_resolve(c, value)
                reason = ""
            for item in newly:
                if item["slug"] not in cat:
                    cat[item["slug"]] = item
                    pending_cache.append(item)
            slug = target["slug"]
            online_notes[slug] = "联网匹配并加入 " + target["title"] + ("。"+reason if reason else "")
            resolved_ops.append(("add", slug))
        ops = resolved_ops
        changes=[];mods=s['mods'].copy();locks=s['locks'].copy()
        if ops==[('undo','')] or b.op=='undo':
            if not s['history']:fail('没有可撤销的修改')
            previous=s['history'].pop()
            if isinstance(previous,dict):
                for key in ('origin','pins'):s.pop(key,None)
                s.update(previous);mods,locks=s['mods'],s['locks']
            else:
                mods,locks=previous
            changes=['已撤销上一轮']
        elif ops:
            for op,k in ops:
                if k not in cat or op not in ('lock','unlock','remove','add'):fail('未识别资源或操作，草稿未变更')
                if op=='lock' and k not in mods:fail('只能锁定包内资源')
                if op=='remove' and k in locks:fail(cat[k]['title']+' 已锁定，请先解锁')
                seq=mods if op in ('add','remove') else locks
                if op in ('add','lock') and k not in seq:
                    seq.append(k)
                    changes.append(online_notes[k] if op=='add' and k in online_notes else {'add':'加入 ','lock':'锁定 '}[op]+cat[k]['title'])
                elif op=='add' and k in seq and k in online_notes:
                    changes.append(cat[k]['title']+' 已在草稿中')
                if op in ('remove','unlock') and k in seq:seq.remove(k);changes.append({'remove':'移除 ','unlock':'解锁 '}[op]+cat[k]['title'])
            for k in mods:
                for dep in cat[k]['required']:
                    if dep not in mods:
                        if ('remove',dep) in ops:fail(cat[k]['title']+' 仍需要 '+dep)
                        mods.append(dep);changes.append('补齐依赖 '+dep)
                if set(cat[k].get('conflicts',[]))&set(mods):fail(cat[k]['title']+' 有已声明的冲突')
            if changes:s['history']=(s['history']+[[s['mods'],s['locks']]])[-30:]
        if not reply:
            s.update(mods=mods,locks=locks,last='；'.join(changes) or '已符合要求')
        if b.op in ("chat", "recommend"):
            message = [b.value, reply or s["last"]]
            if listed:
                message.append("recommendations")
            s["messages"] = (s["messages"] + [message])[-10:]
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if replay(c):
                return draft(c,u)
            if b.request_id:
                c.execute("INSERT INTO pack_requests VALUES(?,?,?,?)",(u["id"],b.request_id,b.op,b.value))
            if pending_cache:app.state.catalog_service.save_entries(c,pending_cache)
            if json.dumps(draft(c,u))!=before:raise HTTPException(409,'另一端刚刚修改了草稿，请刷新重试')
            c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)",(u['id'],json.dumps(s)));return s
    @app.post('/api/pack/export')
    def export(u=Depends(current)):
        with db.connect() as c:
            s=draft(c,u);cat={**allmods(c),**s.get('pins',{})}
            if not s['mods'] and not s.get('shaders'):fail('当前整合包为空')
            files=[cat[k]['file'] for k in s['mods'] if k in cat and cat[k].get('file')]
            shader_pins=s.get('shader_pins') or {}
            files.extend(shader_pins[k]['file'] for k in s.get('shaders') or []
                         if k in shader_pins and (shader_pins[k].get('file') or {}).get('path','').startswith('shaderpacks/'))
            m=dict(formatVersion=1,game='minecraft',name='Block Atlas Survival',versionId='1.0',dependencies={'minecraft':'1.20.1','fabric-loader':'0.19.4'},files=files);code=secrets.token_urlsafe(12)
            c.execute("DELETE FROM bundles WHERE until<?",(int(time.time()),));c.execute("INSERT INTO bundles VALUES(?,?,?)",(code,json.dumps(m),int(time.time())+86400));return {'code':code,'url':'/download/'+code}
    @app.get('/download/{code}')
    def download(code:str):
        with db.connect() as c:r=c.execute('SELECT data FROM bundles WHERE code=? AND until>?',(code,int(time.time()))).fetchone()
        if not r:raise HTTPException(404,'取包码无效或已过期')
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('modrinth.index.json',r[0])
        return Response(buf.getvalue(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="BlockAtlas.mrpack"'})
    @app.get('/pickup')
    def pickup():
        from fastapi.responses import HTMLResponse
        return HTMLResponse('<meta charset=utf-8><meta name=viewport content="width=device-width"><title>方块工坊 · 取包</title><main style="max-width:420px;margin:12vh auto;font:18px system-ui"><h1>领取你的整合包</h1><p>输入手机上生成的取包码。24 小时内有效。</p><form onsubmit="location.href=\'/download/\'+encodeURIComponent(this.code.value.trim());return false"><input name="code" required placeholder="取包码"><button>下载 .mrpack</button></form></main>')
    from .ui_assets import install as install_ui
    install_ui(app, ROOT/'web')
    from .launcher import install as install_launcher
    install_launcher(app, db, current, admin, get_post, draft)
    from .coop import install as install_coop
    install_coop(app, db, current, allmods, draft)

def interpret_offline(text,cat):
    if re.fullmatch('撤销(上一步|上一轮)?',text.strip()):return [('undo','')]
    aliases={'sodium':'性能优化','appleskin':'食物信息','jei':'配方查询','fabric-api':'基础依赖','fallingtree':'伐木'}
    ops=[]
    for part in re.split('[，,；;]|然后|并且',text.strip('。 ')):
        m=re.fullmatch(r'\s*(加上|加入|添加|移除|删除|去掉|解锁|锁定|保留)\s*(.+?)\s*',part)
        if not m:fail('离线指令示例：加上配方查询，锁定性能优化')
        verb,raw_term=m[1],m[2].strip()
        lowered=raw_term.lower()
        key=next((k for k,v in cat.items() if lowered in [k,v['title'].lower(),aliases.get(k)]),None)
        if not key:
            if verb in ('加上','加入','添加'):
                ops.append(('search_add',raw_term))
                continue
            fail('资源未入库或名称不明确：'+raw_term)
        ops.append(({'加上':'add','加入':'add','添加':'add','移除':'remove','删除':'remove','去掉':'remove','解锁':'unlock','锁定':'lock','保留':'lock'}[verb],key))
    return ops

app=create_app(os.environ.get('ATLAS_DATA',ROOT/'data'),extension=install)

