package thinkunderstar.lifemind.lifemindbill.module.pending.controller;

import com.baomidou.mybatisplus.core.metadata.IPage;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.ConfirmResponse;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingCancelRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingConfirmRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.entity.PendingBill;
import thinkunderstar.lifemind.lifemindbill.module.pending.service.PendingBillService;

/** 模块③ 待确认账单接口。路径与 bill_client.py 契约一致。 */
@RestController
@RequestMapping("/pending")
public class PendingBillController {

    private final PendingBillService pendingBillService;

    public PendingBillController(PendingBillService pendingBillService) {
        this.pendingBillService = pendingBillService;
    }

    /** 声明一笔还没付的账。 */
    @PostMapping("/create")
    public Result<PendingBill> create(@Valid @RequestBody PendingCreateRequest request) {
        return pendingBillService.create(request);
    }

    /** 改待确认账。pending 态随便改，无 1 天限制。 */
    @PutMapping("/update")
    public Result<PendingBill> update(@Valid @RequestBody PendingUpdateRequest request) {
        return pendingBillService.update(request);
    }

    /** 转正：pending → confirmed，写一条正式账并回写 confirmed_bill_id。 */
    @PostMapping("/confirm")
    public Result<ConfirmResponse> confirm(@Valid @RequestBody PendingConfirmRequest request) {
        return pendingBillService.confirm(request);
    }

    /** 取消：pending → cancelled，保留记录，从现金流预演移除。body={"id":...} */
    @PostMapping("/cancel")
    public Result<PendingBill> cancel(@Valid @RequestBody PendingCancelRequest request) {
        return pendingBillService.cancel(request.id());
    }

    /** 分页查待确认账。 */
    @GetMapping("/page")
    public Result<IPage<PendingBill>> page(@Valid @ModelAttribute PendingQueryRequest request) {
        return pendingBillService.page(request);
    }
}
