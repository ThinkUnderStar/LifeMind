package thinkunderstar.lifemind.lifemindbill.module.notification.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.notification.entity.BalanceWarningLog;
import thinkunderstar.lifemind.lifemindbill.module.notification.service.BalanceWarningService;
import thinkunderstar.lifemind.lifemindbill.util.UserContext;

import java.util.List;

/**
 * 后台通知：余额不足预警接口。
 *
 * <p>余额预警没有前端界面——它是纯后台能力：每天 09:00 定时扫现金流预演，
 * 发现未来某天余额跌破安全线就落一条预警并投一条站内信，
 * 用户在「通知」页看到的是 message 服务里的站内信，不是这里的记录。
 *
 * <p>下面三个接口只用于运维排查与自测，前端不调用：
 * <ul>
 *     <li>GET  /notification/warnings  查当前用户近 30 天预警</li>
 *     <li>POST /notification/scan      手动触发当前用户扫描（测试/演示用）</li>
 *     <li>POST /notification/scan-all  手动触发全量扫描（运维/演示用）</li>
 * </ul>
 */
@RestController
@RequestMapping("/notification")
public class NotificationController {

    private final BalanceWarningService balanceWarningService;

    public NotificationController(BalanceWarningService balanceWarningService) {
        this.balanceWarningService = balanceWarningService;
    }

    /** 查当前用户的余额预警记录。level：1预警 2严重，不填看全部。 */
    @GetMapping("/warnings")
    public Result<List<BalanceWarningLog>> warnings(
            @RequestParam(value = "level", required = false) Integer level) {
        return balanceWarningService.listMine(level);
    }

    /** 手动触发当前用户的余额预警扫描，返回本次新增条数。 */
    @PostMapping("/scan")
    public Result<Integer> scan() {
        return Result.success(balanceWarningService.scanUser(UserContext.currentUserId()));
    }

    /** 手动触发全量扫描（演示/运维）。 */
    @PostMapping("/scan-all")
    public Result<Integer> scanAll() {
        return Result.success(balanceWarningService.scanAllUsers());
    }
}
