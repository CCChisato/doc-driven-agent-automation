# -*- coding: utf-8 -*-
import xbot
import xbot_visual
from . import package
from .package import variables as glv
import time
from xbot import print


def main(args):
    try:
        商智页面 = xbot_visual.web.create(
            web_type="chrome",
            value="https://ppzh.jd.com/scbrandweb/brand/view/supplyReport/supplyChainPro.html",
            silent_running=False,
            wait_load_completed=True,
            load_timeout="30",
            stop_load_if_load_timeout="handleExcept",
            chrome_file_name=None,
            edge_file_name=None,
            ie_file_name=None,
            bro360_file_name=None,
            firefox_file_name=None,
            arguments=None,
            _block=("main", 1, "打开网页"),
        )

        xbot_visual.web.element.click(
            browser=商智页面,
            element=package.selector("下载数据"),
            simulate=True,
            move_mouse=False,
            clicks="click",
            button="left",
            keys="null",
            delay_after="1",
            anchor_type="center",
            sudoku_part="MiddleCenter",
            offset_x="0",
            offset_y="0",
            timeout="20",
            _block=("main", 2, "点击元素(web)"),
        )

        xbot_visual.web.element.wait(
            browser=商智页面,
            element=package.selector("默认横版"),
            state="appear",
            iswait=True,
            timeout="10",
            _block=("main", 3, "等待元素(web)"),
        )

        xbot_visual.web.element.click(
            browser=商智页面,
            element=package.selector("默认横版"),
            simulate=True,
            move_mouse=False,
            clicks="click",
            button="left",
            keys="null",
            delay_after="1",
            anchor_type="center",
            sudoku_part="MiddleCenter",
            offset_x="0",
            offset_y="0",
            timeout="20",
            _block=("main", 4, "点击元素(web)"),
        )

        xbot_visual.programing.sleep(
            random_number=False,
            seconds="3",
            start_number="1",
            stop_number="5",
            _block=("main", 5, "等待"),
        )

        报表页面 = xbot_visual.web.create(
            web_type="chrome",
            value="https://ppzh.jd.com/brand/reportCenter/myReport.html",
            silent_running=False,
            wait_load_completed=True,
            load_timeout="30",
            stop_load_if_load_timeout="handleExcept",
            chrome_file_name=None,
            edge_file_name=None,
            ie_file_name=None,
            bro360_file_name=None,
            firefox_file_name=None,
            arguments=None,
            _block=("main", 6, "打开网页"),
        )

        xbot_visual.web.element.wait(
            browser=报表页面,
            element=package.selector("报表列表"),
            state="appear",
            iswait=True,
            timeout="15",
            _block=("main", 7, "等待元素(web)"),
        )

        for _ in range(120):
            status_text = xbot_visual.web.element.get_details(
                browser=报表页面,
                element=package.selector("第一行状态"),
                operation="text",
                absolute_url=False,
                attribute_name=None,
                relative_to="screen",
                to96dpi=True,
                timeout="10",
                _block=("main", 8, "获取元素信息(web)"),
            )
            if status_text and "已生成" in status_text:
                break
            xbot_visual.programing.sleep(
                random_number=False,
                seconds="5",
                start_number="1",
                stop_number="5",
                _block=("main", 9, "等待"),
            )

        xbot_visual.web.element.download(
            browser=报表页面,
            scene="Button",
            download_button=package.selector("第一行下载"),
            download_url=None,
            file_folder="D:\\双店电商数据\\影刀下载",
            use_custom_filename=False,
            file_name=None,
            save_behavior="auto_rename",
            wait_complete=True,
            wait_complete_timeout="180",
            simulate=False,
            clipboard_input=False,
            input_type="automatic",
            wait_dialog_appear_timeout="20",
            force_ime_ENG=False,
            send_key_delay="50",
            focus_timeout="1000",
            _block=("main", 10, "下载文件"),
        )

        xbot_visual.programing.log(
            type="info",
            text="京东商智供应链报表下载完成",
            _block=("main", 11, "打印日志"),
        )
    finally:
        pass
