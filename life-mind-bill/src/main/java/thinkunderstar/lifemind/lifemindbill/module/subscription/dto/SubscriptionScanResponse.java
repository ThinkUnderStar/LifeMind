package thinkunderstar.lifemind.lifemindbill.module.subscription.dto;

import java.math.BigDecimal;
import java.util.List;

/**
 * 订阅哨兵扫描结果。
 *
 * <p>只保留两类，都由用户自己填的日期直接推出来，不做任何推断：
 * 试用将到期（trial_end_date 临近）、即将扣款（next_charge_date 临近）。
 * 之前还有「涨价」和「闲置」，它们要靠系统自己记上次金额、推断「多久没用」，
 * 用户没设过也不认，已删除。
 *
 * @param alerts         所有待关注项
 * @param trialEnding    试用将到期条数
 * @param upcomingCharge 即将扣款条数
 * @param monthlyTotal   当前 active 订阅折算的月度总额（weekly×4.33、quarterly÷3、yearly÷12）
 */
public record SubscriptionScanResponse(
        List<SubscriptionAlert> alerts,
        int trialEnding,
        int upcomingCharge,
        BigDecimal monthlyTotal
) {
}
