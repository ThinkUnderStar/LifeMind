package thinkunderstar.lifemind.lifemindbill.module.bill.controller;

import com.baomidou.mybatisplus.core.metadata.IPage;
import jakarta.validation.Valid;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillReverseRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.BillUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.bill.dto.StatisticsResponse;
import thinkunderstar.lifemind.lifemindbill.module.bill.entity.Bill;
import thinkunderstar.lifemind.lifemindbill.module.bill.service.BillService;

import java.time.LocalDate;

/**
 * 模块① 账单接口。路径与 agent 侧 bill_client.py 契约逐字对应：
 * POST /bill/create、PUT /bill/update、POST /bill/reverse、DELETE /bill/{id}、
 * GET /bill/{id}、GET /bill/page、GET /bill/statistics。
 *
 * <p>不接受前端传 userId——归属由网关注入的身份头还原。
 */
@RestController
@RequestMapping("/bill")
public class BillController {

    private final BillService billService;

    public BillController(BillService billService) {
        this.billService = billService;
    }

    /** 记一笔。必填只有方向+金额，日期默认今天。 */
    @PostMapping("/create")
    public Result<Bill> create(@Valid @RequestBody BillCreateRequest request) {
        return billService.create(request);
    }

    /**
     * 改账。金额/方向/日期有 1 天锁定窗口；超期服务端拒绝这三项，
     * 用途/备注仍可补。超期想纠正则走红冲。
     */
    @PutMapping("/update")
    public Result<Bill> update(@Valid @RequestBody BillUpdateRequest request) {
        return billService.update(request);
    }

    /** 红冲：保留原账，另记反向账 + 正确账。 */
    @PostMapping("/reverse")
    public Result<Bill> reverse(@Valid @RequestBody BillReverseRequest request) {
        return billService.reverse(request);
    }

    /**
     * 删除一条刚记错的账。只放行 24 小时内新增的记录，
     * 更早的账服务端拒绝并提示走红冲——历史不该被抹掉。
     */
    @DeleteMapping("/{id}")
    public Result<Void> delete(@PathVariable("id") Long id) {
        return billService.delete(id);
    }

    /** 单笔详情。 */
    @GetMapping("/{id}")
    public Result<Bill> detail(@PathVariable("id") Long id) {
        return billService.detail(id);
    }

    /** 分页查账。 */
    @GetMapping("/page")
    public Result<IPage<Bill>> page(@Valid @ModelAttribute BillQueryRequest request) {
        return billService.page(request);
    }

    /** 收支统计。startDate/endDate 不传统计全部。 */
    @GetMapping("/statistics")
    public Result<StatisticsResponse> statistics(
            @RequestParam(value = "startDate", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate startDate,
            @RequestParam(value = "endDate", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate endDate) {
        return billService.statistics(startDate, endDate);
    }
}
