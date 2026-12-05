package thinkunderstar.lifemind.lifemindbill.module.bill.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 记一笔。必填只有方向和金额——用途、日期都可以不填，别为这两个字段卡用户。
 *
 * @param direction expense-出账 / income-入账
 * @param amount    金额，正数存储
 * @param billDate  账单日期，不填=今天
 * @param purpose   用途，可后补
 * @param note      备注/标签
 */
public record BillCreateRequest(
        @NotBlank(message = "方向不能为空")
        @Pattern(regexp = "expense|income", message = "方向只能是 expense 或 income")
        String direction,

        @NotNull(message = "金额不能为空")
        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal amount,

        LocalDate billDate,

        @Size(max = 128, message = "用途最多 128 字")
        String purpose,

        @Size(max = 512, message = "备注最多 512 字")
        String note
) {
}
