import posixpath
from fnmatch import fnmatchcase

_EXAMPLE_ENV_SUFFIXES = (".example", ".sample", ".template", ".dist")

_SECRET_NAMES = (
    ".env",
    ".env.*",
    "*.pem",
    "id_rsa*",
    "id_ed25519*",
    "credentials.json",
    "secrets.yaml",
    "secrets.yml",
    "service-account*.json",
)

_PROTECTED_NAMES = (
    "pyproject.toml",
    "uv.lock",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "composer.json",
    "composer.lock",
    "requirements*.txt",
    "go.mod",
    "go.sum",
    "cargo.toml",
    "cargo.lock",
    "dockerfile*",
    "docker-compose*",
    "auth.py",
    "*oauth*",
    "*authentication*",
    "*authorization*",
    "*.generated.*",
    "*.gen.*",
)

_PROTECTED_DIRECTORIES = (
    ".git",
    ".github/workflows",
    "terraform",
    "k8s",
    "migrations",
    "alembic/versions",
    "auth",
    "generated",
)


def _normalized(path: str) -> str:
    return posixpath.normpath(path.strip().replace("\\", "/")).lower()


def is_secret_path(path: str) -> bool:
    name = posixpath.basename(_normalized(path))
    if name.startswith(".env.") and name.endswith(_EXAMPLE_ENV_SUFFIXES):
        return False
    return any(fnmatchcase(name, pattern) for pattern in _SECRET_NAMES)


def is_protected_path(path: str) -> bool:
    normalized = _normalized(path)
    name = posixpath.basename(normalized)
    parents = f"/{posixpath.dirname(normalized).strip('/')}/"
    return (
        is_secret_path(path)
        or any(fnmatchcase(name, pattern) for pattern in _PROTECTED_NAMES)
        or any(f"/{directory}/" in parents for directory in _PROTECTED_DIRECTORIES)
    )


def is_temporary_path(path: str) -> bool:
    return _normalized(path).startswith("/tmp/")
