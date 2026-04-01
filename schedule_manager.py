#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
微博广告数据定时推送管理器
- 早上7-10点每30分钟推送一次
- 10点后每1小时推送一次
- 支持钉钉"查询"指令触发实时数据
"""

import json
import time
import requests
import urllib3
import os
import threading
import hashlib
import hmac
import base64
from datetime import datetime, timedelta
from flask import Flask, request, jsonify

# 禁用SSL警告
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 从环境变量读取配置
COOKIES = os.getenv('WEIBO_COOKIES', '')
DINGTALK_WEBHOOK = os.getenv('DINGTALK_WEBHOOK', '')
PORT = int(os.getenv('PORT', 8080))

# 账户列表
ACCOUNTS = [
    {"uid": "7968671500", "name": "账户1"},
    {"uid": "7968671598", "name": "账户2"},
    {"uid": "8240075132", "name": "账户3"},
    {"uid": "7968671428", "name": "账户4"}
]

app = Flask(__name__)


# ─────────────────────────────────────────────
# 数据收集核心逻辑
# ─────────────────────────────────────────────

class WeiboAdCollector:
    def __init__(self):
        self.cookies = COOKIES
        self.dingtalk_webhook = DINGTALK_WEBHOOK

    def fetch_account_balance(self, uid):
        try:
            params = {"app": "superfans", "customer_id": uid}
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://ad.weibo.com/",
                "Origin": "https://ad.weibo.com",
                "Cookie": self.cookies
            }
            response = requests.get(
                "https://gateway.biz.weibo.com/users/account/finance",
                params=params, headers=headers, timeout=10, verify=False
            )
            if response.status_code == 200:
                data = response.json()
                if data.get('code') == 0 and data.get('data'):
                    balance = data['data'].get('account_balance', 0)
                    return float(balance or 0)
            return 0
        except Exception as e:
            print(f"⚠️  获取余额失败 {uid}: {e}")
            return 0

    def fetch_account_data(self, uid):
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            params = {
                "start_time": today,
                "end_time": today,
                "page_size": 20,
                "customer_id": uid,
                "page": 1,
                "promote": "true",
                "report_data": "true",
                "ad_filter_type": 1,
                "fields": "report.consume,report.bhv_71000028_roi,report.bhv_71000028_gmv",
                "position": "tui_ad"
            }
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://ad.weibo.com/",
                "Origin": "https://ad.weibo.com",
                "Cookie": self.cookies
            }
            response = requests.get(
                "https://gateway.biz.weibo.com/v1/ads/promotion/list",
                params=params, headers=headers, timeout=10, verify=False
            )
            if response.status_code == 200:
                data = response.json()
                if data.get('code') == 0 and data.get('data'):
                    sum_data = data['data'].get('sum', {})
                    total_consume = float(sum_data.get('report.consume', 0) or 0)
                    total_gmv = float(sum_data.get('report.bhv_71000028_gmv', 0) or 0)
                    total_roi = float(sum_data.get('report.bhv_71000028_roi', 0) or 0)

                    if total_consume == 0:
                        for ad in data['data'].get('list', []):
                            total_consume += float(ad.get('report', {}).get('consume', 0) or 0)

                    balance = self.fetch_account_balance(uid)
                    return {
                        "uid": uid,
                        "ad_spend": total_consume,
                        "cash_spend": total_consume / 2,
                        "gmv": total_gmv,
                        "roi": total_roi,
                        "balance": balance
                    }
            return None
        except Exception as e:
            print(f"❌ 获取数据失败 {uid}: {e}")
            return None

    def collect_all(self):
        all_data = []
        for account in ACCOUNTS:
            uid = account['uid']
            print(f"📊 获取账户 {uid}...")
            data = self.fetch_account_data(uid)
            if data:
                data['name'] = account['name']
                all_data.append(data)
            time.sleep(1)
        return all_data

    def format_message(self, all_data):
        now = datetime.now()
        msg = f"【微博广告实时数据】{now.strftime('%Y-%m-%d %H:%M:%S')}\n\n"

        total_ad = total_cash = total_gmv = total_roi = total_balance = 0

        for d in all_data:
            msg += f"{d['name']} (uid: {d['uid']})\n"
            msg += f"├─ 广告消耗: ¥{d['ad_spend']:,.2f}\n"
            msg += f"├─ 现金消耗: ¥{d['cash_spend']:,.2f}\n"
            msg += f"├─ 商品订单GMV: ¥{d['gmv']:,.2f}\n"
            msg += f"├─ 商品订单ROI: {d['roi']:.2f}%\n"
            msg += f"└─ 账户余额: ¥{d['balance']:,.2f}\n\n"
            total_ad += d['ad_spend']
            total_cash += d['cash_spend']
            total_gmv += d['gmv']
            total_roi += d['roi']
            total_balance += d['balance']

        avg_roi = total_roi / len(all_data) if all_data else 0
        msg += "━━━━━━━━━━━━━━━━━━━━━\n"
        msg += "【汇总数据】\n"
        msg += f"├─ 总广告消耗: ¥{total_ad:,.2f}\n"
        msg += f"├─ 总现金消耗: ¥{total_cash:,.2f}\n"
        msg += f"├─ 总商品订单GMV: ¥{total_gmv:,.2f}\n"
        msg += f"├─ 平均商品订单ROI: {avg_roi:.2f}%\n"
        msg += f"└─ 总账户余额: ¥{total_balance:,.2f}"
        return msg

    def send_to_dingtalk(self, message):
        try:
            payload = {"msgtype": "text", "text": {"content": message}}
            response = requests.post(self.dingtalk_webhook, json=payload, timeout=10)
            if response.status_code == 200:
                result = response.json()
                if result.get('errcode') == 0:
                    print("✅ 消息发送成功！")
                    return True
            print(f"❌ 发送失败: {response.text}")
            return False
        except Exception as e:
            print(f"❌ 发送失败: {e}")
            return False

    def run(self):
        print(f"\n⏰ 执行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        all_data = self.collect_all()
        if not all_data:
            print("❌ 没有获取到数据")
            return False
        message = self.format_message(all_data)
        print("\n📋 生成的消息:\n")
        print(message)
        return self.send_to_dingtalk(message)


# ─────────────────────────────────────────────
# Flask Web 服务器 - 接收钉钉"查询"指令
# ─────────────────────────────────────────────

@app.route('/', methods=['GET'])
def index():
    return jsonify({"status": "running", "message": "微博广告数据推送服务正在运行"})

@app.route('/dingtalk/callback', methods=['POST'])
def dingtalk_callback():
    """接收钉钉机器人消息"""
    try:
        data = request.get_json()
        print(f"📩 收到钉钉消息: {json.dumps(data, ensure_ascii=False)}")

        # 获取消息内容
        msg_type = data.get('msgtype', '')
        content = ''

        if msg_type == 'text':
            content = data.get('text', {}).get('content', '').strip()
        
        print(f"📝 消息内容: {content}")

        # 判断是否是"查询"指令
        if '查询' in content:
            print("🔍 收到查询指令，开始获取实时数据...")
            # 在后台线程中执行，避免超时
            thread = threading.Thread(target=handle_query)
            thread.daemon = True
            thread.start()
            return jsonify({"msgtype": "text", "text": {"content": "⏳ 正在查询实时数据，请稍候..."}})
        
        return jsonify({"msgtype": "text", "text": {"content": ""}})

    except Exception as e:
        print(f"❌ 处理钉钉消息失败: {e}")
        return jsonify({"error": str(e)}), 500


def handle_query():
    """处理查询请求"""
    try:
        collector = WeiboAdCollector()
        all_data = collector.collect_all()
        if all_data:
            message = collector.format_message(all_data)
            collector.send_to_dingtalk(message)
        else:
            collector.send_to_dingtalk("❌ 查询失败，请稍后重试")
    except Exception as e:
        print(f"❌ 查询处理失败: {e}")


# ─────────────────────────────────────────────
# 定时推送管理器
# ─────────────────────────────────────────────

def get_next_run_time():
    now = datetime.now()
    hour = now.hour
    minute = now.minute

    if 7 <= hour < 10:
        if minute < 30:
            next_run = now.replace(minute=30, second=0, microsecond=0)
        else:
            next_run = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        if next_run.hour >= 10:
            next_run = now.replace(hour=10, minute=0, second=0, microsecond=0)
    elif hour >= 10:
        next_run = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        if next_run.hour > 23:
            next_run = (now + timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
    else:
        next_run = now.replace(hour=7, minute=0, second=0, microsecond=0)

    return next_run


def schedule_loop():
    """定时推送循环（在后台线程运行）"""
    print("=" * 60)
    print("🚀 微博广告数据定时推送管理器启动")
    print("=" * 60)
    print("📅 推送规则:")
    print("   • 7:00 - 10:00: 每30分钟推送一次")
    print("   • 10:00 以后: 每1小时推送一次")
    print("=" * 60)

    while True:
        try:
            now = datetime.now()
            next_run = get_next_run_time()
            wait_seconds = (next_run - now).total_seconds()

            print(f"\n⏳ 当前时间: {now.strftime('%H:%M:%S')}")
            print(f"📍 下次运行: {next_run.strftime('%H:%M:%S')} (等待 {int(wait_seconds)} 秒)")

            if wait_seconds > 0:
                time.sleep(wait_seconds)

            collector = WeiboAdCollector()
            collector.run()
            time.sleep(1)

        except Exception as e:
            print(f"❌ 定时任务错误: {e}")
            time.sleep(60)


# ─────────────────────────────────────────────
# 启动入口
# ─────────────────────────────────────────────

if __name__ == "__main__":
    # 在后台线程启动定时推送
    schedule_thread = threading.Thread(target=schedule_loop)
    schedule_thread.daemon = True
    schedule_thread.start()

    # 启动 Flask Web 服务器（主线程）
    print(f"🌐 Web 服务器启动，监听端口 {PORT}")
    print(f"📡 钉钉回调地址: https://worker-production-d57c.up.railway.app/dingtalk/callback")
    app.run(host='0.0.0.0', port=PORT, debug=False)
