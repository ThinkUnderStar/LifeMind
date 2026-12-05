package thinkunderstar.lifemind.lifemindbill.module.subscription.dto;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 哨兵扫描出的一条待关注项。
 *
 * @param id      订阅ID
 * @param name    订阅名
 * @param type    trial_ending（试用将到期）/ upcoming_charge（即将扣款）
 * @param message 人话提示
 * @param date    相关日期：扣款日或试用到期日
 * @param amount  涉及金额
 */
public record SubscriptionAlert(
        Long id,
        String name,
        String type,
        String message,
        LocalDate date,
        BigDecimal amount
) {
}
