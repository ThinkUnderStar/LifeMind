package thinkunderstar.lifemind.lifemindbill.module.notification.service;

import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.notification.entity.BalanceWarningLog;

import java.util.List;

/**
 * 后台通知：余额不足预警。
 *
 * <p>不是独立模块，是账单服务里的一个后台能力：定时按现金流预演扫描，
 * 未来 N 天某天预计余额跌破安全线就落一条预警，并尽力投递 MQ（失败降级只落库）。
 */
public interface BalanceWarningService {

    /** 定时任务入口：扫描所有有账本数据的用户，返回本次新增预警条数。 */
    int scanAllUsers();

    /** 扫描指定用户，返回本次新增预警条数。 */
    int scanUser(Long userId);

    /** 查当前登录用户的预警记录（近 30 天，按预警日期倒序）。level 为空看全部。 */
    Result<List<BalanceWarningLog>> listMine(Integer level);
}
