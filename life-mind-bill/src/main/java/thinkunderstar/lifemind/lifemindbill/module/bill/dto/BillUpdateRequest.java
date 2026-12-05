package thinkunderstar.lifemind.lifemindbill.module.bill.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 改账单。字段为 null 表示不改，不是清空。
 *
 * <p>金额/方向/日期有 1 天锁定窗口（按 create_time 算，创建当日 + 次日 24:00 前），
 * 超期后这三项被服务端拒绝；用途/备注仍可补。
 */
public record BillUpdateRequest(
        @NotNull(message = "账单ID不能为空")
        Long id,

        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal amount,

        @Pattern(regexp = "expense|income", message = "方向只能是 expense 或 income")
        String direction,

        LocalDate billDate,

        @Size(max = 128, message = "用途最多 128 字")
        String purpose,

        @Size(max = 512, message = "备注最多 512 字")
        String note
) {
}
