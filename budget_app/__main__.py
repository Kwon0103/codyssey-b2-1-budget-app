import sys

from .cli import main

if __name__ == "__main__":
    # 저장이 끝난 뒤 파이프 인코딩으로 표현할 수 없는 문자는 이스케이프한다.
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
