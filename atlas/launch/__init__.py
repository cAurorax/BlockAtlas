"""启动游戏 feature: install, configure and launch the pinned 1.20.1 + Fabric runtime.

Layout
------
``spec``          version pin, paths and the optional-dependency loader
``java``          local Java discovery and runtime catalog
``memory``        heap recommendation from RAM and mod count
``settings``      settings table, custom JVM arguments, request models
``runtime``       game install task, install state, command assembly
``process``       running-game registry and failure-log retention
``dialogs``       native Windows file dialogs and export naming
``logs``          path whitelist for log files picked in the dialog
``mods_sync``     sync the active pack draft into ``.minecraft/mods``
``log_analysis``  stdlib-only log parsing, evidence packs and AI diagnosis
``diagnosis``     labels for streamed diagnosis stages
``routes``        all HTTP route registration
"""
from . import (
    diagnosis,
    dialogs,
    java,
    log_analysis,
    logs,
    memory,
    mods_sync,
    process,
    routes,
    runtime,
    settings,
    spec,
)
from .dialogs import (
    DPI_BOOTSTRAP,
    choose_open_path,
    choose_save_path,
    export_filename,
    reveal_in_explorer,
)
from .java import (
    java_catalog,
    remember_java,
    resolve_java,
    scan_java,
)
from .logs import allowed_log_path, picked_recently, remember_picked
from .memory import machine_info, memory_ceiling, recommend_memory
from .process import (
    FAILURE_LOG_NAME,
    GAMES,
    LAST_FAILURE,
    GameProcess,
    GameRegistry,
    clear_failure,
    failure_log_path,
    record_failure,
)
from .routes import install
from .runtime import (
    INSTALL,
    InstallTask,
    build_command,
    install_runtime,
    install_state,
    mod_stats,
)
from .settings import (
    DEFAULT_SETTINGS,
    SCHEMA,
    JavaScanInput,
    LaunchInput,
    LaunchSettingsInput,
    RevealInput,
    ensure_columns,
    load_settings,
    parse_jvm_args,
    save_settings,
)
from .spec import (
    JAVA_RELEASE_TIMEOUT,
    JAVA_SCAN_LIMIT,
    JAVA_SEARCH_ROOTS,
    JVM_ARGS_MAX,
    JVM_HEAP_FLAGS,
    JVM_RESERVED_FLAGS,
    LAUNCH_VERSION,
    LOADER,
    LOADER_VERSION,
    MEMORY_MAX,
    MEMORY_MIN,
    MINECRAFT_VERSION,
    SIZE_MAX,
    USERNAME_RE,
    WIDTH_MIN,
    _mcl,
    minecraft_dir,
    offline_uuid,
    root_dir,
)
