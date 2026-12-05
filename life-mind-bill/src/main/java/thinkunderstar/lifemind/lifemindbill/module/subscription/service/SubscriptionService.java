package thinkunderstar.lifemind.lifemindbill.module.subscription.service;

import com.baomidou.mybatisplus.core.metadata.IPage;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionScanResponse;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.entity.Subscription;

/**
 * 模块② 订阅哨兵业务。
 *
 * <p>哨兵只负责「看」和「管」：订阅增删改查 + {@link #scan()} 扫出
 * 「试用将到期 / 即将扣款」两类提醒。它不记账——到扣款日由
 * {@code SubscriptionChargeService} 生成待确认账与站内通知。
 */
public interface SubscriptionService {

    Result<Subscription> create(SubscriptionCreateRequest request);

    Result<Subscription> update(SubscriptionUpdateRequest request);

    /** 取消订阅：status → cancelled，保留记录。 */
    Result<Subscription> cancel(Long id);

    /**
     * 跳过本期：只把 nextChargeDate 按周期推进到下一个未来日期，不生成任何账单。
     *
     * <p>正常扣款走的是「到点生成待确认账 → 用户确认转正」，这个方法用于
     * 用户已在别处记过账、不想再多一条待确认的情况。
     */
    Result<Subscription> renew(Long id);

    Result<Subscription> detail(Long id);

    Result<IPage<Subscription>> page(SubscriptionQueryRequest request);

    /** 逻辑删除。 */
    Result<Void> delete(Long id);

    /** 扫描全部 active 订阅，返回「试用将到期 / 即将扣款」+ 月度总额。 */
    Result<SubscriptionScanResponse> scan();
}
