"""Example users and posts. The caller selects the app and storage directory."""

from datetime import datetime, timedelta, timezone

from atlas.packs.catalog import allmods
from atlas.social.postpacks import publish
from backend.auth.security import hash_password, now

from .paths import DEMO, FRONTEND


def _publish_examples(con, posts):
    """Only the four posts created in this transaction may receive example packs."""
    catalog = allmods(con)
    base = publish(con, posts["sodium"], {"mods": ["sodium"]}, catalog)
    forest = publish(
        con,
        posts["fallingtree"],
        {"mods": ["sodium", "fallingtree"]},
        catalog,
        parent_vid=base,
    )
    publish(con, posts["jei"], {"mods": ["sodium", "jei"]}, catalog, parent_vid=base)
    publish(
        con,
        posts["appleskin"],
        {"mods": ["sodium", "fallingtree", "appleskin"]},
        catalog,
        parent_vid=forest,
    )
    con.executemany(
        "INSERT INTO pack_trials VALUES(?,?,?,?,?,?)",
        [
            (base, 3, "成功", "基础帧率稳定，适合作为底层模板", None, now()),
            (forest, 4, "成功", "连锁伐木配合 Sodium 流畅运行", None, now()),
        ],
    )


def seed_demo(app):
    """Populate an empty community once, even when two launchers start together."""
    if app.state.mode == "local":
        raise ValueError("本机服务不保存社区账号，请在社区或单机模式初始化演示数据。")
    with app.state.db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT count(*) FROM users").fetchone()[0]:
            return
        for name, nick, pwd in [
            ("admin", "工坊管理员", "Admin123!"),
            ("alice", "北岸松林", "Alice123!"),
            ("bob", "林地巡游者", "Bob12345!"),
            ("carol", "红石档案员", "Carol123!"),
        ]:
            c.execute(
                "INSERT INTO users(username,nickname,password,role,created_at,last_active) VALUES(?,?,?,?,?,?)",
                (name, nick, hash_password(pwd), "admin" if name == "admin" else "user", now(), now()),
            )
        posts = {}
        for i, (uid, txt, tag, slug, path) in enumerate(
            [
                (
                    3,
                    "林场日志｜一斧伐倒整棵树\n从树底砍下一块木头，整棵树就跟着倒了。",
                    "生存",
                    "fallingtree",
                    DEMO / "assets/tree.mp4",
                ),
                (
                    4,
                    "工作台旁的配方手册\n这张图来自 JEI 的项目图库。做复杂机器时，可以留在游戏里核对每一步材料。",
                    "合成",
                    "jei",
                    FRONTEND / "images/jei-scene.jpg",
                ),
                (
                    2,
                    "水下光照对比\nSodium 作者图库展示了水下渲染差异。装之前建议先保存原来的实例。",
                    "性能",
                    "sodium",
                    FRONTEND / "images/sodium-scene.jpg",
                ),
                (
                    4,
                    "周末联机：出发前看看食物还能补多少饱食度。有没有人想一起去找村庄？",
                    "联机",
                    "appleskin",
                    None,
                ),
            ]
        ):
            stamp = (datetime.now(timezone.utc) - timedelta(hours=(i + 1) * 4)).isoformat()
            pid = c.execute(
                "INSERT INTO posts(user_id,content,visibility,created_at,updated_at) VALUES(?,?,?,?,?)",
                (uid, txt, "public", stamp, stamp),
            ).lastrowid
            posts[slug] = pid
            c.execute("INSERT INTO tags VALUES(?,?)", (pid, tag))
            c.execute("INSERT INTO links VALUES(?,?,?)", (pid, slug, 3 if i == 0 else 0))
            if slug:
                c.execute(
                    "INSERT INTO post_markers(pid,sec,slug,label) VALUES(?,?,?,?)",
                    (pid, 3 if i == 0 else 0, slug, "一斧连锁伐木" if i == 0 else ""),
                )
            if path:
                raw = path.read_bytes()
                (app.state.uploads / path.name).write_bytes(raw)
                video = path.suffix == ".mp4"
                c.execute(
                    "INSERT INTO media(user_id,post_id,filename,kind,mime,size,created_at) VALUES(?,?,?,?,?,?,?)",
                    (
                        uid,
                        pid,
                        path.name,
                        "video" if video else "image",
                        "video/mp4" if video else "image/jpeg",
                        len(raw),
                        stamp,
                    ),
                )
            other = 2 if uid != 2 else 3
            c.execute("INSERT INTO ratings VALUES(?,?,?)", (pid, other, 5))
            c.execute(
                "INSERT INTO comments(post_id,user_id,content,created_at) VALUES(?,?,?,?)",
                (
                    pid,
                    other,
                    [
                        "已经加进我的生存包了。",
                        "这个配方界面找材料挺方便。",
                        "准备对比一下我的整合包。",
                        "周末可以一起！",
                    ][i],
                    stamp,
                ),
            )

        # 真实 1.20.1 模组实机演示：未经剪辑的 Minecraft Forge 1.20.1 JEI 实机录屏，仅标注画面里真实存在的 JEI
        showcase = DEMO / "assets/minecraft-showcase.webm"
        if showcase.exists():
            stamp_now = datetime.now(timezone.utc).isoformat()
            pid5 = c.execute(
                "INSERT INTO posts(user_id,content,visibility,created_at,updated_at) VALUES(?,?,?,?,?)",
                (2, "JEI 实时检索配方\n打开背包，右侧就能搜物品、查配方。", "public", stamp_now, stamp_now),
            ).lastrowid
            c.execute("INSERT INTO tags VALUES(?,?)", (pid5, "实机演示"))
            c.execute("INSERT INTO links VALUES(?,?,?)", (pid5, "jei", 2))
            c.executemany(
                "INSERT INTO post_markers(pid,sec,slug,label,box) VALUES(?,?,?,?,?)",
                [
                    (pid5, 2, "jei", "右侧 JEI 物品列表与搜索面板", "[0.64,0.03,0.99,0.96]"),
                ],
            )
            raw = showcase.read_bytes()
            (app.state.uploads / showcase.name).write_bytes(raw)
            c.execute(
                "INSERT INTO media(user_id,post_id,filename,kind,mime,size,created_at) VALUES(?,?,?,?,?,?,?)",
                (2, pid5, showcase.name, "video", "video/webm", len(raw), stamp_now),
            )
            c.execute("INSERT INTO ratings VALUES(?,?,?)", (pid5, 3, 5))
            c.execute(
                "INSERT INTO comments(post_id,user_id,content,created_at) VALUES(?,?,?,?)",
                (pid5, 3, "原来可以直接点时间轴看物品栏，找到了！", stamp_now),
            )

        _publish_examples(c, posts)
        c.execute(
            "INSERT INTO friends(requester,receiver,status,created_at) VALUES(2,3,'accepted',?)", (now(),)
        )
        c.execute(
            "INSERT INTO friends(requester,receiver,status,created_at) VALUES(4,2,'pending',?)", (now(),)
        )
