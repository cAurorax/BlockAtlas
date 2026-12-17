"""Headless checks for Mod previews, player video and image attachments."""
from fastapi import HTTPException

from tests.support.browser import run_browser


def fixture(app):
    provider = app.state.catalog_service.provider

    def project(slug):
        if slug not in {"demo-preview", "demo-search"}:
            raise HTTPException(502, "外部项目服务暂不可用")
        return {
            "slug": slug, "title": "Preview Mod", "project_type": "mod",
            "description": "A work in progress", "icon_url": "",
            "body": '<p><br><img src="https://invalid.example/art" alt="Divider"></p>\n\n'
                    '## 功能介绍\n\n**预览内容** [官网](https://modrinth.com/)\n\n'
                    '<p><br></p>\n\n<br>\n\n'
                    '| Loader | Status |\n|---|---|\n| Fabric | Supported |\n\n'
                    '<script>window.example=1</script><a href="javascript:void(0)">unsafe</a>'
                    '<img src="https://invalid.example/pixel" onerror="window.example=1">',
        }

    def remote(path):
        if path.startswith("search?"):
            return {"hits": [project("demo-search")], "total_hits": 1}
        if path.startswith(("project/demo-preview/version?", "project/demo-search/version?")):
            return [{"version_type": "beta", "version_number": "0.4-beta"}]
        if path == "project/demo-preview":
            return project("demo-preview")
        raise AssertionError(path)

    provider.project_info = project
    provider._remote = remote


if __name__ == "__main__":
    run_browser("community/media.cjs", prepare=fixture)
