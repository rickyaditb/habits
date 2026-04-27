import sys
import urllib.error
import urllib.request


def check_service():
    try:
        response = urllib.request.urlopen("http://localhost:8080/health", timeout=3)
        if response.status == 200:
            sys.exit(0)
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"Health check failed: {e}")

    sys.exit(1)


if __name__ == "__main__":
    check_service()
