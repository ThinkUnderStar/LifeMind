package thinkunderstar.lifemind.lifemindbill.module.bill.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.CashflowPreviewResponse;
import thinkunderstar.lifemind.lifemindbill.module.bill.service.BillService;

/**
 * 现金流预演。正式账 + 待确认账 + 订阅扣款叠成未来逐日余额曲线。
 * 这是预估不是精确账单，前端/agent 回话要用「预计」「可能」。
 */
@RestController
@RequestMapping("/cashflow")
public class CashflowController {

    private final BillService billService;

    public CashflowController(BillService billService) {
        this.billService = billService;
    }

    @GetMapping("/preview")
    public Result<CashflowPreviewResponse> preview(
            @RequestParam(value = "days", defaultValue = "30") int days) {
        return billService.cashflow(days);
    }
}
