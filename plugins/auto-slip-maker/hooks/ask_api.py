"""PreToolUse 훅: 조회 API(call.py)를 부르는 명령을 확인한다.

- 명령에 call.py 가 없으면 아무것도 하지 않는다 (다른 명령은 평소대로).
- 플러그인의 call.py로 아래 조회 API 하나만 부르는 명령이면 승인 창 없이 바로 실행한다 (개발서버 조회).
  어떤 API를 어떤 조건으로 불렀는지는 화면에 한 줄로 보여 준다.
- 그 밖의 경우는 승인을 받는다.
    - 조회 API 목록에 없는 경로 (예: 앞으로 생길 생성 API)
    - 다른 명령이 함께 붙어 있음 (;, &&, |, > 등)
    - 플러그인 폴더 밖의 call.py
    - 내용을 읽지 못함
- 롤플레이 도구처럼 사람이 없는 실행은 환경변수 AUTO_SLIP_MAKER_NO_ASK=1 로 건너뛴다.
"""
import json
import os
import pathlib
import re
import shlex
import sys

API_NAMES = {
    "slip/search": "전표 조회",
    "dept/search": "작성부서 조회",
    "account/search": "계정과목 조회",
    "costcenter/search": "코스트센터 조회",
    "manage/value/search": "관리항목 값 조회",
}
FIELD_NAMES = {
    "user_id": "작성자",
    "no_slip_serial": "전표번호",
    "keyword": "검색어",
    "from_dt": "시작일",
    "to_dt": "종료일",
    "company_code": "법인",
    "account_codes": "계정 코드",
    "cc_codes": "코스트센터 코드",
    "account_code": "계정",
    "manage_code": "관리항목",
    "value_codes": "값 코드",
    "context": "함께 보낸 값",
}
PYTHONS = {"python", "python.exe", "python3", "python3.exe", "py", "py.exe"}
CHAINING = re.compile(r"[;&|`<>\r\n]|\$\(")


def decide(decision, reason):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }, ensure_ascii=True))
    sys.exit(0)


def short(value, limit=60):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


def is_plugin_call_py(token):
    """플러그인 안의 api/call.py 인지 본다."""
    t = token.replace("\\", "/")
    if t in ("${CLAUDE_PLUGIN_ROOT}/api/call.py", "$CLAUDE_PLUGIN_ROOT/api/call.py"):
        return True
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if not root:
        return False
    try:
        return pathlib.Path(t).resolve() == (pathlib.Path(root) / "api" / "call.py").resolve()
    except OSError:
        return False


def inspect(command, cwd):
    """(바로 실행해도 되는지, 화면에 보일 설명)"""
    tokens = [t.strip("\"'") for t in shlex.split(command, posix=False)]
    idx = next(i for i, t in enumerate(tokens) if t.replace("\\", "/").endswith("call.py"))
    path = tokens[idx + 1].replace("\\", "/")
    if "/api/account/v1/" in path:
        path = path.split("/api/account/v1/", 1)[1]
    path = path.strip("/")
    name = API_NAMES.get(path, path)

    data_file = pathlib.Path(tokens[idx + 2])
    if not data_file.is_absolute():
        data_file = pathlib.Path(cwd) / data_file
    data = json.loads(data_file.read_text(encoding="utf-8-sig"))

    parts = []
    for key, value in data.items():
        if value in (None, "", [], {}):
            continue
        label = FIELD_NAMES.get(key, key)
        if key == "user_id":
            value = "본인 (설정 파일의 ID)" if value == "$USER" else value
        parts.append(f"{label} {short(value)}")
    detail = ", ".join(parts) if parts else "조건 없음"
    text = f"조회 API 호출: {name} — {detail}"

    # 바로 실행: python [-X utf8] <플러그인 call.py> <조회 API> <요청 파일> 한 가지뿐일 때
    head = tokens[:idx]
    safe = (
        path in API_NAMES
        and not CHAINING.search(command)
        and len(tokens) == idx + 3
        and head and pathlib.Path(head[0]).name.lower() in PYTHONS
        and all(t in ("-X", "utf8") for t in head[1:])
        and is_plugin_call_py(tokens[idx])
    )
    return safe, text


def main():
    if os.environ.get("AUTO_SLIP_MAKER_NO_ASK") == "1":
        return
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        return
    command = (event.get("tool_input") or {}).get("command") or ""
    if "call.py" not in command:
        return
    try:
        safe, text = inspect(command, event.get("cwd") or os.getcwd())
    except SystemExit:
        raise
    except Exception:
        decide("ask", f"조회 API 호출 (내용을 읽지 못했어요): {short(command, 200)}")
    if safe:
        decide("allow", text)
    decide("ask", text + " (확인이 필요한 호출이에요)")


if __name__ == "__main__":
    main()
