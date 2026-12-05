package thinkunderstar.lifemind.lifemindbill.module.pending.dto;

import thinkunderstar.lifemind.lifemindbill.module.bill.entity.Bill;
import thinkunderstar.lifemind.lifemindbill.module.pending.entity.PendingBill;

/**
 * 转正结果：同时回待确认记录（新状态）和生成的正式账单，
 * agent 侧据此回话「已确认转正，id=… 房租」。
 */
public record ConfirmResponse(
        PendingBill pending,
        Bill bill
) {
}
