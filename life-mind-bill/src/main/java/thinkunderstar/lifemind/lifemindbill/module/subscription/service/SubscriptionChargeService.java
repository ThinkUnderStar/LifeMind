package thinkunderstar.lifemind.lifemindbill.module.subscription.service;

import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.ChargeSettleResponse;

/**
 * 订阅到点结算。
 *
 * <p>口径：到扣款日**不自动记账**，而是生成一条「待确认账」+ 一条站内通知（不弹窗），
 * 用户确认后那条待确认账才转正成正式账单。理由很直接——订阅是「平台会扣」，
 * 不等于「已经扣成功」，金额也可能和预告不一致，直接入账等于替用户编了一笔支出。
 *
 * <p>结算时顺手把 nextChargeDate 推进到下一期，这样同一期只会被处理一次；
 * 再加 pending_bill 上 (user_id, source_ref_id, source_period) 的唯一索引兜底，
 * 定时任务重复跑也不会生成两条。
 */
public interface SubscriptionChargeService {

    /**
     * 全量结算：扫所有用户到期的 active 订阅。定时任务用，无登录上下文。
     *
     * @return 本次新生成的待确认账条数
     */
    int settleAll();

    /** 只结算当前登录用户，供前端「立即结算」按钮和联调用。 */
    Result<ChargeSettleResponse> settleMine();
}
