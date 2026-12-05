package thinkunderstar.lifemind.lifemindbill.module.pending.dto;

import jakarta.validation.constraints.NotNull;

/** 取消待确认账：body={"id":...}，与 agent bill_client 契约一致。 */
public record PendingCancelRequest(
        @NotNull(message = "待确认账单ID不能为空")
        Long id
) {
}
