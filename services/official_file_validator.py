"""Resource-bounded subprocess for parsing one untrusted file; no external access."""
import sys

def main():
    # Fail closed if the deployment platform cannot provide the resource limits.
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (192 * 1024 * 1024, 192 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ImportError, OSError, ValueError):
        return 3
    from services.official_dossiers import MAX_FILE_BYTES, _validate_file_content
    try:
        if len(sys.argv) != 2:
            return 3
        data = sys.stdin.buffer.read(MAX_FILE_BYTES + 1)
        return 0 if _validate_file_content(sys.argv[1], data) else 2
    except Exception:
        return 3

if __name__ == "__main__":
    sys.exit(main())
