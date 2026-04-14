def clean_command(cmd_str: str) -> str:
    """경로를 제거하고 핵심 명령어와 인자만 남김"""
    if not cmd_str:
        return "N/A"

    parts = cmd_str.split()
    if not parts:
        return cmd_str

    # 실행 파일 경로 제거
    parts[0] = parts[0].split("/")[-1]

    # 두 번째 요소(스크립트)가 경로라면 파일명만 남김
    if len(parts) > 1 and "/" in parts[1] and not parts[1].startswith("-"):
        parts[1] = parts[1].split("/")[-1]

    return " ".join(parts)


def truncate_string(text: str, limit: int = 30) -> str:
    """문자열이 limit을 넘으면 ... 처리"""
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text
