"""Search the local reference gallery or ask a configured vision model about a selected crop."""
import base64
import io
import json
import os
import re
from . import ai_settings
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, File, Form, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

ART = Path(__file__).parent / "web" / "images"
REF = {"jei":"jei-scene.jpg","sodium":"sodium-scene.jpg","fallingtree":"tree.png"}
WORDS = {
    "jei":"配方 合成 物品栏 菜单 recipe inventory crafting",
    "appleskin":"饱食 饥饿 食物 苹果 food hunger",
    "fallingtree":"树 砍伐 伐木 木头 tree chopping",
    "sodium":"性能 渲染 水下 光照 帧率 水底 underwater rendering fps",
    "lithium":"物理 性能 tick 优化",
    "xaeros-minimap":"小地图 雷达 导航 坐标 minimap hud",
    "journeymap":"大地图 世界地图 导航 map",
    "iris":"光影 阴影 水面 体积光 shader shaders",
    "jade":"方块信息 血条 准星 提示 tooltip hud",
    "zoomify":"缩放 望远镜 放大 zoom",
    "waystones":"传送 石碑 传送点 waystone teleport",
    "inventory-profiles-next":"背包 整理 排序 inventory sort",
}
def signature(img):
    return list(ImageOps.fit(img.convert("RGB"),(10,10),method=Image.Resampling.BILINEAR).tobytes())
@lru_cache(maxsize=10)
def tiles(filename):
    with Image.open(ART/filename) as im:
        im.thumbnail((460,360))
        w,h=im.size
        return [signature(im.crop((int(x*(1-f)*w),int(y*(1-f)*h),int((x*(1-f)+f)*w),int((y*(1-f)+f)*h)))) for f in (1,.7,.45,.25) for x in (0,.33,.67,1) for y in (0,.33,.67,1)]
def local(img,query,cat):
    q=query.strip().lower();sig=signature(img);rows=[]
    for k,v in cat.items():
        matches=[w for w in [k,v["title"].lower(),*WORDS.get(k,"").split()] if w and w in q]
        dist=min((sum(abs(x-y) for x,y in zip(sig,t))/len(sig) for t in tiles(REF[k])),default=255) if k in REF else 255
        if matches or dist<28:
            rows.append((bool(matches),-dist,k,"；".join(filter(None,["描述命中："+matches[0] if matches else "", "所选区域与本地参考图的颜色及布局接近" if dist<28 else ""]))))
    return "本地参考图与描述检索",[(k,why) for _,__,k,why in sorted(rows,reverse=True)[:3]]
def model(img,query,cat,cfg):
    buf=io.BytesIO();img.thumbnail((896,896));img.save(buf,"JPEG",quality=84)
    candidates=[(k,v["title"],v.get("description","")[:180],WORDS.get(k,"")) for k,v in list(cat.items())[:100]]
    prompt='根据所选 Minecraft 截图和玩家需求，描述可见线索，从给出的候选选择可能实现类似效果的 Mod，不声称识别出实际安装的组件；同时可给出1-3个简短英文 Modrinth 搜索词（search_queries）用于全网补充检索。以纯 JSON 返回 {"observation":"中文描述","matches":[{"slug":"库内标识","reason":"依据"}],"search_queries":["minimap"]}'
    payload={"messages":[{"role":"system","content":prompt},{"role":"user","content":[{"type":"text","text":json.dumps([query,candidates],ensure_ascii=False)},{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode()}}]}],"max_tokens":750}
    try:
        raw=ai_settings.request_chat(cfg,payload)
        result=json.loads(re.sub(r"^```(?:json)?\s*|\s*```$","",raw.strip()));observed=result["observation"];assert isinstance(observed,str)
        rows=[];seen=set()
        for m in result["matches"]:
            if m["slug"] in cat and m["slug"] not in seen and isinstance(m["reason"],str):
                rows.append((m["slug"],m["reason"][:320]));seen.add(m["slug"])
        raw_queries=result.get("search_queries") or []
        queries=[]
        if isinstance(raw_queries,list):
            for q_item in raw_queries:
                if isinstance(q_item,str):
                    clean_q=q_item.strip()[:80]
                    if clean_q and clean_q not in queries:
                        queries.append(clean_q)
        return observed[:480],rows[:4],queries[:3]
    except HTTPException:raise
    except Exception as e:raise HTTPException(502,"视觉模型未返回有效结果。可取消在线模式后用本地图库搜索。") from e

def install(app,db,current):
    @app.get("/api/vision/status")
    def status(u=Depends(current)):return {"online":ai_settings.player_config(db,"vision",u["id"]).enabled}
    @app.get("/api/vision/cloud-lookup")
    def cloud_lookup(q:str="",u=Depends(current)):
        clean=q.strip()[:120]
        if not clean:
            return {"query":"","items":[]}
        svc=getattr(app.state,"catalog_service",None)
        if not svc:
            raise HTTPException(503,"云端检索服务未就绪")
        with db.connect() as c:
            return svc.search_online(c,clean,limit=6)
    @app.post("/api/vision/search")
    def search(image:UploadFile=File(...), box:str=Form("[0,0,1,1]"), query:str=Form("",max_length=240), online:bool=Form(False), cloud:bool=Form(False), u=Depends(current)):
        raw=image.file.read(8*1024*1024+1)
        if len(raw)>8*1024*1024:raise HTTPException(413,"图片不能超过 8 MB")
        try:
            with Image.open(io.BytesIO(raw)) as src:
                if src.format not in ("JPEG","PNG","WEBP") or src.width*src.height>18_000_000:raise ValueError()
                original=ImageOps.exif_transpose(src).convert("RGB")
            x,y,r,b=map(float,json.loads(box))
            if not(0<=x<r<=1 and 0<=y<b<=1):raise ValueError()
            w,h=original.size;cut=original.crop((round(x*w),round(y*h),round(r*w),round(b*h)))
            if min(cut.size)<6:raise ValueError()
        except (UnidentifiedImageError,Image.DecompressionBombError,OSError,ValueError,TypeError):raise HTTPException(422,"请使用有效的 JPG、PNG 或 WebP，并扩大选区")
        with db.connect() as c:catalog={k:json.loads(d) for k,d in c.execute("SELECT slug,data FROM resources ORDER BY slug")}
        cfg=ai_settings.player_config(db,"vision",u["id"]) if online else None
        if online and not cfg.enabled:raise HTTPException(503,"未配置视觉模型")
        if online:
            observation,rows,model_queries=model(cut,query,catalog,cfg)
        else:
            observation,rows=local(cut,query,catalog)
            model_queries=[]
        suggested_queries=list(model_queries)
        clean_q=query.strip()
        if clean_q:
            svc=getattr(app.state,"catalog_service",None)
            norm=svc.provider.normalize_query(clean_q) if svc else clean_q
            if norm and norm not in suggested_queries:
                suggested_queries.append(norm)
        cloud_matches=[]
        cloud_error=""
        if cloud and suggested_queries:
            svc=getattr(app.state,"catalog_service",None)
            if svc:
                matched_slugs={k for k,_ in rows}
                seen_cloud=set()
                try:
                    with db.connect() as c:
                        for q_term in suggested_queries[:2]:
                            res=svc.search_online(c,q_term,limit=6)
                            for hit in res.get("items") or []:
                                slug=hit["slug"]
                                if slug in matched_slugs or slug in seen_cloud:
                                    continue
                                seen_cloud.add(slug)
                                cloud_matches.append(hit)
                                if len(cloud_matches)>=6:
                                    break
                            if len(cloud_matches)>=6:
                                break
                except HTTPException as exc:
                    cloud_error=str(exc.detail)
                except Exception:
                    cloud_error="Modrinth 云端检索暂不可用"
        return {
            "mode":"在线视觉模型" if online else "本地相似检索",
            "observation":observation,
            "crop":list(cut.size),
            "matches":[{"slug":k,"title":catalog[k]["title"],"version":catalog[k]["version"],"source":catalog[k]["source"],"reason":why} for k,why in rows],
            "suggested_queries":suggested_queries[:3],
            "cloud_matches":cloud_matches,
            "cloud_error":cloud_error,
        }

