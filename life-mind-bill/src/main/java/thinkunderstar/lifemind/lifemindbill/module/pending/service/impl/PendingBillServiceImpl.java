package thinkunderstar.lifemind.lifemindbill.module.pending.service.impl;

import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import thinkunderstar.lifemind.lifemindbill.common.Result;
import thinkunderstar.lifemind.lifemindbill.common.ResultCode;
import thinkunderstar.lifemind.lifemindbill.exception.BusinessException;
import thinkunderstar.lifemind.lifemindbill.module.bill.entity.Bill;
import thinkunderstar.lifemind.lifemindbill.module.bill.mapper.BillMapper;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.ConfirmResponse;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingConfirmRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingCreateRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingQueryRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.dto.PendingUpdateRequest;
import thinkunderstar.lifemind.lifemindbill.module.pending.entity.PendingBill;
import thinkunderstar.lifemind.lifemindbill.module.pending.mapper.PendingBillMapper;
import thinkunderstar.lifemind.lifemindbill.module.pending.service.PendingBillService;
import thinkunderstar.lifemind.lifemindbill.util.UserContext;

import java.math.BigDecimal;
import java.time.LocalDate;

/**
 * 模块③ 待确认账单实现。
 *
 * <p><b>转正</b>：pending → confirmed，在同一条记录上改状态并写 confirmed_bill_id，
 * 不是复制生成新待确认记录；正式账另写一条。金额以 actualAmount 为准（不传按预告）。
 */
@Slf4j
@Service
public class PendingBillServiceImpl extends ServiceImpl<PendingBillMapper, PendingBill>
        implements PendingBillService {

    private final BillMapper billMapper;

    public PendingBillServiceImpl(BillMapper billMapper) {
        this.billMapper = billMapper;
    }

    @Override
    public Result<PendingBill> create(PendingCreateRequest request) {
        Long userId = UserContext.currentUserId();
        PendingBill item = new PendingBill();
        item.setUserId(userId);
        item.setDirection(request.direction());
        item.setAmount(request.amount());
        item.setExpectedDate(request.expectedDate() == null ? LocalDate.now() : request.expectedDate());
        item.setPurpose(request.purpose());
        item.setNote(request.note());
        item.setStatus("pending");
        item.setSource(UserContext.currentClient());
        baseMapper.insert(item);
        log.info("建待确认账: userId={} id={}", userId, item.getId());
        return Result.success(item);
    }

    @Override
    public Result<PendingBill> update(PendingUpdateRequest request) {
        Long userId = UserContext.currentUserId();
        PendingBill item = owned(request.id(), userId);
        if ("confirmed".equals(item.getStatus()) || "cancelled".equals(item.getStatus())) {
            throw new BusinessException(ResultCode.FORBIDDEN,
                    "已转正或已取消的待确认账不能再改。");
        }
        if (request.direction() != null) item.setDirection(request.direction());
        if (request.amount() != null) item.setAmount(request.amount());
        if (request.expectedDate() != null) item.setExpectedDate(request.expectedDate());
        if (request.purpose() != null) item.setPurpose(request.purpose());
        if (request.note() != null) item.setNote(request.note());
        baseMapper.updateById(item);
        log.info("改待确认账: userId={} id={}", userId, item.getId());
        return Result.success(item);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public Result<ConfirmResponse> confirm(PendingConfirmRequest request) {
        Long userId = UserContext.currentUserId();
        PendingBill item = owned(request.id(), userId);
        if (!"pending".equals(item.getStatus())) {
            throw new BusinessException(ResultCode.FORBIDDEN,
                    "只有待确认状态的账才能转正，当前状态：" + item.getStatus());
        }

        BigDecimal amount = request.actualAmount() == null ? item.getAmount() : request.actualAmount();
        Bill bill = new Bill();
        bill.setUserId(userId);
        bill.setDirection(item.getDirection());
        bill.setAmount(amount);
        bill.setBillDate(LocalDate.now());
        bill.setPurpose(item.getPurpose());
        bill.setNote(request.note() != null ? request.note() : item.getNote());
        bill.setSource("pending_confirm");
        billMapper.insert(bill);

        // 同一条记录改状态，不复制；confirmed_bill_id 回写正式账
        item.setStatus("confirmed");
        item.setConfirmedBillId(bill.getId());
        baseMapper.updateById(item);

        log.info("待确认转正: userId={} pending={} bill={}", userId, item.getId(), bill.getId());
        return Result.success(new ConfirmResponse(item, bill));
    }

    @Override
    public Result<PendingBill> cancel(Long id) {
        Long userId = UserContext.currentUserId();
        PendingBill item = owned(id, userId);
        if ("confirmed".equals(item.getStatus())) {
            throw new BusinessException(ResultCode.FORBIDDEN, "已转正的账不能取消，请红冲正式账单。");
        }
        // 重复取消幂等
        if (!"cancelled".equals(item.getStatus())) {
            item.setStatus("cancelled");
            baseMapper.updateById(item);
        }
        log.info("取消待确认账: userId={} id={}", userId, item.getId());
        return Result.success(item);
    }

    @Override
    public Result<IPage<PendingBill>> page(PendingQueryRequest request) {
        Long userId = UserContext.currentUserId();
        int pageNum = request.pageNum() == null ? 1 : request.pageNum();
        int pageSize = request.pageSize() == null ? 50 : request.pageSize();
        IPage<PendingBill> page = baseMapper.selectPage(
                new Page<>(pageNum, pageSize),
                Wrappers.lambdaQuery(PendingBill.class)
                        .eq(PendingBill::getUserId, userId)
                        .eq(request.status() != null, PendingBill::getStatus, request.status())
                        .orderByDesc(PendingBill::getExpectedDate)
                        .orderByDesc(PendingBill::getId)
        );
        return Result.success(page);
    }

    private PendingBill owned(Long id, Long userId) {
        PendingBill item = baseMapper.selectById(id);
        if (item == null || !userId.equals(item.getUserId())) {
            throw new BusinessException(ResultCode.NOT_FOUND, "待确认账单不存在。");
        }
        return item;
    }
}
