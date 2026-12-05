package thinkunderstar.lifemind.lifemindbill.module.subscription.controller;

import com.baomidou.mybatisplus.core.metadata.IPage;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.ChargeSettleResponse;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionScanResponse;
import thinkunderstar.lifemind.lifemindbill.module.subscription.dto.SubscriptionUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.subscription.entity.Subscription;
import thinkunderstar.lifemind.lifemindbill.module.subscription.service.SubscriptionChargeService;
import thinkunderstar.lifemind.lifemindbill.module.subscription.service.SubscriptionService;

/**
 * 模块② 订阅哨兵接口。
 *
 * <ul>
 *     <li>POST   /subscription/create     新增</li>
 *     <li>PUT    /subscription/update     修改</li>
 *     <li>POST   /subscription/{id}/cancel 取消</li>
 *     <li>POST   /subscription/{id}/renew  跳过本期（只推进扣款日，不记账）</li>
 *     <li>GET    /subscription/{id}        详情</li>
 *     <li>GET    /subscription/page        分页</li>
 *     <li>DELETE /subscription/{id}        删除</li>
 *     <li>GET    /subscription/scan        哨兵扫描：试用将到期 / 即将扣款</li>
 *     <li>POST   /subscription/settle      立即结算当前用户到期的订阅，生成待确认账</li>
 * </ul>
 */
@RestController
@RequestMapping("/subscription")
public class SubscriptionController {

    private final SubscriptionService subscriptionService;
    private final SubscriptionChargeService chargeService;

    public SubscriptionController(SubscriptionService subscriptionService,
                                  SubscriptionChargeService chargeService) {
        this.subscriptionService = subscriptionService;
        this.chargeService = chargeService;
    }

    @PostMapping("/create")
    public Result<Subscription> create(@Valid @RequestBody SubscriptionCreateRequest request) {
        return subscriptionService.create(request);
    }

    @PutMapping("/update")
    public Result<Subscription> update(@Valid @RequestBody SubscriptionUpdateRequest request) {
        return subscriptionService.update(request);
    }

    @PostMapping("/{id}/cancel")
    public Result<Subscription> cancel(@PathVariable("id") Long id) {
        return subscriptionService.cancel(id);
    }

    @PostMapping("/{id}/renew")
    public Result<Subscription> renew(@PathVariable("id") Long id) {
        return subscriptionService.renew(id);
    }

    @GetMapping("/{id}")
    public Result<Subscription> detail(@PathVariable("id") Long id) {
        return subscriptionService.detail(id);
    }

    @GetMapping("/page")
    public Result<IPage<Subscription>> page(@Valid @ModelAttribute SubscriptionQueryRequest request) {
        return subscriptionService.page(request);
    }

    @DeleteMapping("/{id}")
    public Result<Void> delete(@PathVariable("id") Long id) {
        return subscriptionService.delete(id);
    }

    /** 哨兵扫描：一次列出试用将到期、即将扣款两类提醒。 */
    @GetMapping("/scan")
    public Result<SubscriptionScanResponse> scan() {
        return subscriptionService.scan();
    }

    /**
     * 立即结算当前用户到期的订阅：生成待确认账 + 非弹窗通知，并推进扣款日。
     *
     * <p>定时任务每天 00:05 会自动跑一次；这个接口给前端手动触发和联调用。
     */
    @PostMapping("/settle")
    public Result<ChargeSettleResponse> settle() {
        return chargeService.settleMine();
    }
}
