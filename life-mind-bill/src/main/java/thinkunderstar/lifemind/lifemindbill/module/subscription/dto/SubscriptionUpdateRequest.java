package thinkunderstar.lifemind.lifemindbill.module.subscription.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 改订阅。字段为 null 表示不改。
 */
public record SubscriptionUpdateRequest(
        @NotNull(message = "订阅ID不能为空")
        Long id,

        @Size(max = 100, message = "订阅名最多 100 字")
        String name,

        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal amount,

        @Size(max = 8, message = "币种最多 8 字")
        String currency,

        @Pattern(regexp = "weekly|monthly|quarterly|yearly", message = "周期只能是 weekly/monthly/quarterly/yearly")
        String cycle,

        LocalDate nextChargeDate,

        LocalDate trialEndDate,

        @Size(max = 50, message = "分类最多 50 字")
        String category,

        @Pattern(regexp = "active|cancelled|expired", message = "状态只能是 active/cancelled/expired")
        String status,

        @Size(max = 500, message = "备注最多 500 字")
        String note
) {
}
