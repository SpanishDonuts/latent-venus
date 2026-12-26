package io.wlxz.lvflasher;

import java.io.IOException;

/** 串口 shell 的最小接口：发一行命令，拿回它的输出。 */
public interface Shell {
    /** 发送 text + "\r"，在 waitMs 内读到提示符或静默即返回。 */
    String cmd(String text, int waitMs) throws IOException;

    void close();

    boolean isOpen();

    String describe();
}
