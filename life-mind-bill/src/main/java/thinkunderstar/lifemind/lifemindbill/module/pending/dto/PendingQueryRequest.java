package thinkunderstar.lifemind.lifemindbill.module.pending.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;

/** 分页查待确认账单。status: pending/confirmed/cancelled，不填看全部。 */
public record PendingQueryRequest(
        @Min(value = 1, message = "页码从1开始")
        Integer pageNum,

        @Min(value = 1, message = "每页至少1条")
        @Max(value = 50, message = "每页最多50条")
        Integer pageSize,

        @Pattern(regexp = "pending|confirmed|cancelled", message = "状态不合法")
        String status
) {
}
