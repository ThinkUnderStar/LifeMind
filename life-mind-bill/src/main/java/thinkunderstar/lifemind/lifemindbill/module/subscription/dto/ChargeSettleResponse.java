package thinkunderstar.lifemind.lifemindbill.module.subscription.dto;

import java.util.List;

/**
 * 一次「到点结算」的结果。
 *
 * @param generated  本次新生成的待确认账条数
 * @param skipped    命中幂等（这一期已经生成过）跳过的条数
 * @param pendingIds 新生成的待确认账ID，前端可直接跳到待确认面板
 */
public record ChargeSettleResponse(
        int generated,
        int skipped,
        List<Long> pendingIds
) {
}
