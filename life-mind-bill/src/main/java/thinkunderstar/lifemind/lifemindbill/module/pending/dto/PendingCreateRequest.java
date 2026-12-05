package thinkunderstar.lifemind.lifemindbill.module.pending.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 声明一笔待确认账：会有钱进出但还没付。必填只有方向和金额。
 */
public record PendingCreateRequest(
        @NotBlank(message = "方向不能为空")
        @Pattern(regexp = "expense|income", message = "方向只能是 expense 或 income")
        String direction,

        @NotNull(message = "金额不能为空")
        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal amount,

        LocalDate expectedDate,

        @Size(max = 128, message = "用途最多 128 字")
        String purpose,

        @Size(max = 512, message = "备注最多 512 字")
        String note
) {
}
