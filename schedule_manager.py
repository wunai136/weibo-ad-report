#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
微博广告数据定时推送管理器
早上7-10点每30分钟推送一次，10点后每1小时推送一次
支持云端部署（从环境变量读取敏感信息）
"""

import json
import time
import requests
import os
from datetime import datetime, timedelta
from pathlib import Path
import sys
import subprocess

# 配置 - 从环境变量读取敏感信息
COOKIES = os.getenv('WEIBO_COOKIES', '')
DINGTALK_WEBHOOK = os.getenv('DINGTALK_WEBHOOK', '')

class ScheduleManager:
    def __init__(self):
        self.running = True
        
    def get_next_run_time(self):
        """计算下一次运行时间"""
        now = datetime.now()
        current_hour = now.hour
        current_minute = now.minute
        
        # 7-10点：每30分钟
        if 7 <= current_hour < 10:
            # 计算下一个30分钟的时间点
            if current_minute < 30:
                next_minute = 30
                next_hour = current_hour
            else:
                next_minute = 0
                next_hour = current_hour + 1
            
            next_run = now.replace(hour=next_hour, minute=next_minute, second=0, microsecond=0)
            
            # 如果超过10点，改为10点
            if next_run.hour >= 10:
                next_run = now.replace(hour=10, minute=0, second=0, microsecond=0)
        
        # 10点后：每1小时
        elif current_hour >= 10:
            next_hour = current_hour + 1
            next_run = now.replace(hour=next_hour, minute=0, second=0, microsecond=0)
            
            # 如果超过23点，改为明天7点
            if next_run.hour > 23:
                next_run = (now + timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
        
        # 7点前：改为今天7点
        else:
            next_run = now.replace(hour=7, minute=0, second=0, microsecond=0)
        
        return next_run
    
    def run_script(self):
        """运行数据收集脚本"""
        try:
            print(f"\n{'='*60}")
            print(f"⏰ 执行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"{'='*60}")
            
            # 直接调用数据收集函数，而不是运行子进程
            collector = WeiboAdCollector()
            return collector.run()
            
        except Exception as e:
            print(f"❌ 执行脚本失败: {e}")
            return False
    
    def run(self):
        """主循环"""
        print("=" * 60)
        print("🚀 微博广告数据定时推送管理器启动")
        print("=" * 60)
        print("📅 推送规则:")
        print("   • 7:00 - 10:00: 每30分钟推送一次")
        print("   • 10:00 以后: 每1小时推送一次")
        print("=" * 60)
        
        while self.running:
            try:
                now = datetime.now()
                next_run = self.get_next_run_time()
                
                wait_seconds = (next_run - now).total_seconds()
                
                print(f"\n⏳ 当前时间: {now.strftime('%H:%M:%S')}")
                print(f"📍 下次运行: {next_run.strftime('%H:%M:%S')} (等待 {int(wait_seconds)} 秒)")
                
                # 等待到下一次运行时间
                if wait_seconds > 0:
                    time.sleep(wait_seconds)
                
                # 执行脚本
                self.run_script()
                
                # 等待1秒，避免重复执行
                time.sleep(1)
                
            except KeyboardInterrupt:
                print("\n\n⛔ 管理器已停止")
                self.running = False
            except Exception as e:
                print(f"❌ 错误: {e}")
                time.sleep(60)  # 出错后等待1分钟再重试


class WeiboAdCollector:
    def __init__(self):
        self.cookies = COOKIES
        self.dingtalk_webhook = DINGTALK_WEBHOOK
        self.all_data = []
        
    def fetch_account_balance(self, uid):
        """获取账户余额"""
        try:
            print(f"💰 正在获取账户 {uid} 的余额...")
            
            params = {
                "app": "superfans",
                "customer_id": uid
            }
            
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
                "Referer": "https://ad.weibo.com/",
                "Origin": "https://ad.weibo.com",
                "Cookie": self.cookies
            }
            
            response = requests.get("https://gateway.biz.weibo.com/users/account/finance", params=params, headers=headers, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                
                if data.get('code') == 0 and data.get('data'):
                    balance = data['data'].get('account_balance', 0)
                    if balance is None:
                        balance = 0
                    return float(balance)
                else:
                    print(f"⚠️  无法获取余额: {data.get('message', '未知错误')}")
                    return 0
            else:
                print(f"⚠️  HTTP错误: {response.status_code}")
                return 0
        except Exception as e:
            print(f"⚠️  获取余额失败: {e}")
            return 0
    
    def fetch_account_data(self, uid):
        """获取单个账户的实时数据"""
        try:
            print(f"📊 正在获取账户 {uid} 的数据...")
            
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
                "fields": "report.consume,report.pv,report.ecpm,report.ctr,report.traffic_bhv_rate,report.landpage_transform,report.landpage_transform_cost,report.bhv_71000028_roi,report.bhv_71000028_gmv",
                "position": "tui_ad"
            }
            
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
                "Referer": "https://ad.weibo.com/",
                "Origin": "https://ad.weibo.com",
                "Cookie": self.cookies
            }
            
            response = requests.get("https://gateway.biz.weibo.com/v1/ads/promotion/list", params=params, headers=headers, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                
                if data.get('code') == 0 and data.get('data'):
                    sum_data = data['data'].get('sum', {})
                    total_consume = float(sum_data.get('report.consume', 0) or 0)
                    total_gmv = float(sum_data.get('report.bhv_71000028_gmv', 0) or 0)
                    total_roi = float(sum_data.get('report.bhv_71000028_roi', 0) or 0)
                    
                    if total_consume == 0:
                        ads = data['data'].get('list', [])
                        total_consume = 0
                        for ad in ads:
                            report = ad.get('report', {})
                            total_consume += float(report.get('consume', 0) or 0)
                    
                    cash_spend = total_consume / 2
                    balance = self.fetch_account_balance(uid)
                    
                    result = {
                        "uid": uid,
                        "ad_spend": total_consume,
                        "cash_spend": cash_spend,
                        "gmv": total_gmv,
                        "roi": total_roi,
                        "balance": balance
                    }
                    
                    print(f"✅ 数据获取成功: 消耗¥{total_consume:.2f}, GMV¥{total_gmv:.2f}, ROI {total_roi:.2f}%, 余额¥{balance:.2f}")
                    return result
                else:
                    print(f"❌ API返回错误: {data.get('message', '未知错误')}")
                    return None
            else:
                print(f"❌ HTTP错误: {response.status_code}")
                return None
        except Exception as e:
            print(f"❌ 获取数据失败: {e}")
            return None
    
    def collect_all_data(self):
        """收集所有账户的数据"""
        self.all_data = []
        
        accounts = [
            {"uid": "7968671500", "name": "账户1"},
            {"uid": "7968671598", "name": "账户2"},
            {"uid": "8240075132", "name": "账户3"},
            {"uid": "7968671428", "name": "账户4"}
        ]
        
        for i, account in enumerate(accounts, 1):
            uid = account['uid']
            
            print(f"\n{'='*50}")
            print(f"处理账户 {i}/{len(accounts)}: {uid}")
            print(f"{'='*50}")
            
            data = self.fetch_account_data(uid)
            if data:
                data['name'] = account.get('name', f'账户{i}')
                self.all_data.append(data)
            
            time.sleep(1)
        
        return len(self.all_data) > 0
    
    def format_message(self):
        """格式化消息"""
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        current_time = now.strftime("%H:%M:%S")
        message = f"【微博广告数据日报】{today} {current_time}\n\n"
        
        total_ad_spend = 0
        total_cash_spend = 0
        total_gmv = 0
        total_roi_sum = 0
        total_balance = 0
        
        for i, data in enumerate(self.all_data, 1):
            uid = data['uid']
            name = data.get('name', f'账户{i}')
            ad_spend = data['ad_spend']
            cash_spend = data['cash_spend']
            gmv = data['gmv']
            roi = data['roi']
            balance = data['balance']
            
            message += f"{name} (uid: {uid})\n"
            message += f"├─ 广告消耗: ¥{ad_spend:,.2f}\n"
            message += f"├─ 现金消耗: ¥{cash_spend:,.2f}\n"
            message += f"├─ 商品订单GMV: ¥{gmv:,.2f}\n"
            message += f"├─ 商品订单ROI: {roi:.2f}%\n"
            message += f"└─ 账户余额: ¥{balance:,.2f}\n\n"
            
            total_ad_spend += ad_spend
            total_cash_spend += cash_spend
            total_gmv += gmv
            total_roi_sum += roi
            total_balance += balance
        
        avg_roi = total_roi_sum / len(self.all_data) if self.all_data else 0
        
        message += "━━━━━━━━━━━━━━━━━━━━━\n"
        message += "【汇总数据】\n"
        message += f"├─ 总广告消耗: ¥{total_ad_spend:,.2f}\n"
        message += f"├─ 总现金消耗: ¥{total_cash_spend:,.2f}\n"
        message += f"├─ 总商品订单GMV: ¥{total_gmv:,.2f}\n"
        message += f"├─ 平均商品订单ROI: {avg_roi:.2f}%\n"
        message += f"└─ 总账户余额: ¥{total_balance:,.2f}"
        
        return message
    
    def send_to_dingtalk(self, message):
        """发送消息到钉钉"""
        try:
            print("\n📤 正在发送到钉钉...")
            payload = {
                "msgtype": "text",
                "text": {
                    "content": message
                }
            }
            
            response = requests.post(self.dingtalk_webhook, json=payload, timeout=10)
            
            if response.status_code == 200:
                result = response.json()
                if result.get('errcode') == 0:
                    print("✅ 消息发送成功！")
                    return True
                else:
                    print(f"❌ 钉钉返回错误: {result.get('errmsg')}")
                    return False
            else:
                print(f"❌ HTTP错误: {response.status_code}")
                return False
        except Exception as e:
            print(f"❌ 发送失败: {e}")
            return False
    
    def run(self):
        """主流程"""
        print("=" * 50)
        print("🚀 微博广告数据收集开始")
        print("=" * 50)
        
        if not self.collect_all_data():
            print("❌ 没有成功获取任何数据")
            return False
        
        message = self.format_message()
        print("\n📋 生成的消息:\n")
        print(message)
        
        success = self.send_to_dingtalk(message)
        
        print("\n" + "=" * 50)
        if success:
            print("✅ 任务完成！")
        else:
            print("❌ 任务失败")
        print("=" * 50)
        
        return success

if __name__ == "__main__":
    manager = ScheduleManager()
    manager.run()
