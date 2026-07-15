# Production Hardening Notes

## Identity and authorization

RBAC permission checks nằm tại FastAPI dependencies. OIDC role claims được map sang local role/permission model. Legacy admin key chỉ là migration bridge và bị tắt mặc định.

## Audit behavior

Audit write được thực hiện như best-effort secondary record: lỗi ghi audit được log và đo metric nhưng không được phép che mất exception nghiệp vụ gốc. Với yêu cầu compliance nghiêm ngặt, có thể nâng thành transactional outbox để business mutation và audit intent commit cùng transaction.

## Agent configuration consistency

Configuration JSON dùng distributed lock và atomic replace. Multi-worker reload thông qua Redis revision. Run đang hoạt động giữ compiled agent bundle đã bind; run mới resolve version/config mới.

File-backed definitions phù hợp GitOps và quy mô nhỏ/trung bình. Khi nhiều region hoặc nhiều writer, nên chuyển sang PostgreSQL versioned registry với draft/published/deprecated states.

## Error taxonomy

Application errors có stable `ErrorCode`. HTTP status vẫn được dùng theo semantic chuẩn; frontend không parse message text để quyết định hành vi.

## Integration strategy

Fake LLM chỉ xác minh protocol/runtime contract. Staging vẫn cần contract tests riêng cho provider thật, đặc biệt reasoning blocks, streamed tool calls, rate limits và error payload.
