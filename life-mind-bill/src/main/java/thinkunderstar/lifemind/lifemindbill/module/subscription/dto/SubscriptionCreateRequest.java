package thinkunderstar.lifemind.lifemindbill.module.subscription.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 新增一笔订阅。name + amount + cycle + nextChargeDate 必填，其余可选。
 *
 * @param name           订阅名
 * @param amount         每期金额
 * @param currency       币种，默认 CNY
 * @param cycle          weekly/monthly/quarterly/yearly
 * @param nextChargeDate 下次扣款日
 * @param trialEndDate   试用到期日，非空表示试用中
 * @param category       分类
 * @param note           备注
 */
public record SubscriptionCreateRequest(
        @NotBlank(message = "订阅名不能为空")
        @Size(max = 100, message = "订阅名最多 100 字")
        String name,

        @NotNull(message = "金额不能为空")
        @DecimalMin(value = "0.01", message = "金额必须是正数")
        BigDecimal amount,

        @Size(max = 8, message = "币种最多 8 字")
        String currency,

        @NotBlank(message = "周期不能为空")
        @Pattern(regexp = "weekly|monthly|quarterly|yearly", message = "周期只能是 weekly/monthly/quarterly/yearly")
        String cycle,

        @NotNull(message = "下次扣款日不能为空")
        LocalDate nextChargeDate,

        LocalDate trialEndDate,

        @Size(max = 50, message = "分类最多 50 字")
        String category,

        @Size(max = 500, message = "备注最多 500 字")
        String note
) {
}
