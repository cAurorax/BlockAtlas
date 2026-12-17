"""启动游戏 feature: install, configure and launch the pinned 1.20.1 + Fabric runtime.

Layout
------
``spec``          version pin, paths and the optional-dependency loader
``instances``     stable installation identities and local pack associations
``tasks``         install/sync journals and interrupted-task recovery
``java``          local Java discovery and runtime catalog
``memory``        heap recommendation from RAM and mod count
``settings``      settings table, custom JVM arguments, request models
``runtime``       game install task, install state, command assembly
``downloads``     checked game, Java and Fabric downloads with mirror fallback
``process``       running-game registry and failure-log retention
``dialogs``       native Windows file dialogs and export naming
``logs``          path whitelist for log files picked in the dialog
``mods_sync``     transactionally sync Mod and shader archives into ``.minecraft``
``log_analysis``  shared command-line and web log API
``log_evidence``  error grouping and redacted evidence budgets
``log_rules``     offline diagnosis and verdict review
``log_model``     verified model responses and bounded follow-up queries
``diagnosis``     labels for streamed diagnosis stages
``log_parser``    log discovery, parsing and redaction
``log_routes``    HTTP handlers for logs, failure details and diagnosis
``game_chat``     per-process game assistant grants
``startup``       resolve settings, prepare launch and spawn process
``routes``        launcher route registration and mutual exclusion
"""

from importlib import import_module

# Importing the log parser or a settings validator must not load the launcher,
# its process registry or the complete web application. Keep the older public
# names available on demand. Internal callers import their owning modules.
_EXPORTS = {
    "dialogs": (
        "choose_install_directory",
        "choose_open_path",
        "choose_save_path",
        "export_filename",
        "reveal_in_explorer",
    ),
    "java": (
        "java_catalog",
        "remember_java",
        "resolve_java",
        "scan_java",
    ),
    "logs": (
        "allowed_log_path",
        "picked_recently",
        "remember_picked",
    ),
    "memory": (
        "machine_info",
        "memory_ceiling",
        "recommend_memory",
    ),
    "process": (
        "FAILURE_LOG_NAME",
        "GAMES",
        "LAST_FAILURE",
        "GameProcess",
        "GameRegistry",
        "clear_failure",
        "failure_log_path",
        "record_failure",
    ),
    "routes": ("install",),
    "runtime": (
        "INSTALL",
        "InstallTask",
        "build_command",
        "install_runtime",
        "install_state",
        "mod_stats",
    ),
    "settings": (
        "DEFAULT_SETTINGS",
        "SCHEMA",
        "JavaScanInput",
        "LaunchInput",
        "LaunchSettingsInput",
        "RevealInput",
        "ensure_columns",
        "load_settings",
        "parse_jvm_args",
        "save_settings",
    ),
    "spec": (
        "JAVA_RELEASE_TIMEOUT",
        "JAVA_SCAN_LIMIT",
        "JAVA_SEARCH_ROOTS",
        "JVM_ARGS_MAX",
        "JVM_HEAP_FLAGS",
        "JVM_RESERVED_FLAGS",
        "LAUNCH_VERSION",
        "LOADER",
        "LOADER_VERSION",
        "MEMORY_MAX",
        "MEMORY_MIN",
        "MINECRAFT_VERSION",
        "SIZE_MAX",
        "USERNAME_RE",
        "WIDTH_MIN",
        "_mcl",
        "minecraft_dir",
        "offline_uuid",
        "root_dir",
    ),
}
_OWNERS = {name: module for module, names in _EXPORTS.items() for name in names}
_SUBMODULES = (
    "diagnosis",
    "dialogs",
    "java",
    "log_analysis",
    "logs",
    "memory",
    "mods_sync",
    "process",
    "routes",
    "runtime",
    "settings",
    "spec",
)
__all__ = [*_SUBMODULES, *(name for name in _OWNERS if not name.startswith("_"))]


def __getattr__(name):
    if name in _SUBMODULES:
        return import_module(f".{name}", __name__)
    if name not in _OWNERS:
        raise AttributeError(name)
    value = getattr(import_module(f".{_OWNERS[name]}", __name__), name)
    globals()[name] = value
    return value
