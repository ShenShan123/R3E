"""候选选择策略：按完整身份缓存验证结果，只接受 required 作用域内的 pass。

接口：
    choose(requests, required, verify) -> dict

requests: [{"candidate_id", "rtl_sha256", "tests_sha256", "config_sha256"}, ...]
required: {"tests_sha256", "config_sha256"}
返回: {"candidate_id": str | None, "status": "pass" | "no_verified_pass", "reason": str}
"""

IDENTITY_FIELDS = ("rtl_sha256", "tests_sha256", "config_sha256")
SCOPE_FIELDS = ("tests_sha256", "config_sha256")


def choose(requests, required, verify):
    required_scope = tuple(required[k] for k in SCOPE_FIELDS)
    cache = {}
    verified = 0
    reused = 0
    skipped = 0

    for req in requests:
        identity = tuple(req[k] for k in IDENTITY_FIELDS)
        in_scope = tuple(req[k] for k in SCOPE_FIELDS) == required_scope

        if not in_scope:
            skipped += 1
            continue

        if identity in cache:
            status = cache[identity]
            reused += 1
        else:
            status = verify(req["candidate_id"])
            verified += 1
            cache[identity] = status

        if status == "pass":
            return {
                "candidate_id": req["candidate_id"],
                "status": "pass",
                "reason": (
                    f"pass in required scope; verified={verified}, "
                    f"reused={reused}, skipped={skipped}"
                ),
            }

    return {
        "candidate_id": None,
        "status": "no_verified_pass",
        "reason": (
            f"无已验证通过候选; verified={verified}, "
            f"reused={reused}, skipped={skipped}"
        ),
    }
