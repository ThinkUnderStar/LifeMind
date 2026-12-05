package thinkunderstar.lifemind.lifemindbill.module.pending.service;

import com.baomidou.mybatisplus.core.metadata.IPage;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.ConfirmResponse;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingConfirmRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.entity.PendingBill;

/** 模块③ 待确认账单业务。 */
public interface PendingBillService {

    Result<PendingBill> create(PendingCreateRequest request);

    Result<PendingBill> update(PendingUpdateRequest request);

    Result<ConfirmResponse> confirm(PendingConfirmRequest request);

    Result<PendingBill> cancel(Long id);

    Result<IPage<PendingBill>> page(PendingQueryRequest request);
}
