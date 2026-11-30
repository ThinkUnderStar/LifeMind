package thinkunderstar.lifemind.lifemindhealth.controller;

import com.baomidou.mybatisplus.core.metadata.IPage;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.EmotionDiaryQueryRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.response.EmotionDiaryResponse;
import thinkunderstar.lifemind.lifemindhealth.service.core.EmotionDiaryService;

import java.time.LocalDate;

/**
 * 情绪日记接口（面向前端，走网关身份头）。
 *
 * <p>日记由定时任务自动生成，前端只读取，没有「用户新建日记」的接口。
 */
@RestController
@RequestMapping("/emotion")
public class EmotionDiaryController {

    private final EmotionDiaryService diaryService;

    public EmotionDiaryController(EmotionDiaryService diaryService) {
        this.diaryService = diaryService;
    }

    /**
     * 分页查询当前用户的日记。
     */
    @GetMapping("/page")
    public Result<IPage<EmotionDiaryResponse>> page(@ModelAttribute EmotionDiaryQueryRequest queryRequest) {
        return diaryService.page(queryRequest);
    }

    /**
     * 取指定日期的日记，可空。
     */
    @GetMapping("/by-date")
    public Result<EmotionDiaryResponse> getByDate(
            @RequestParam("date") @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate date) {
        return diaryService.getByDate(date);
    }
}
