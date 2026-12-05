package thinkunderstar.lifemind.lifemindbill.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindbill.common.Result;

/**
 * 启动自检接口：网关接入后可用 /life-mind/bill/ping 确认服务活着。
 * 需要走网关带身份，不接受匿名访问。
 */
@RestController
public class PingController {

    @GetMapping("/ping")
    public Result<String> ping() {
        return Result.success("pong");
    }
}
