package thinkunderstar.lifemind.lifemindbill.module.pending.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 改待确认账单。pending 态随便改，没有 1 天限制——钱都还没付。
 */
public record PendingUpdateRequest(
        @NotNull(message = "待确认账单ID不能为空")
        Long id,

        @Pattern(regexp = "expense|income", message = "方向只能是 expense 或 income")
        String direction,

        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal amount,

        LocalDate expectedDate,

        @Size(max = 128, message = "用途最多 128 字")
        String purpose,

        @Size(max = 512, message = "备注最多 512 字")
        String note
) {
}
