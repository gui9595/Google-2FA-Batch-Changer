"""
批量更改 Google 账号 2FA 密钥 一键脚本 (V2 - 分批处理版)
使用方法：python batch_change_2fa.py
"""
import asyncio
import sys
import os
import time

# 设置路径
SRC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
sys.path.insert(0, SRC_DIR)

from database import DBManager
from bit_api import BitBrowserAPI

# ==================== 配置 ====================
ACCOUNTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "accounts.txt")
CONCURRENCY = 1          # 并发数（可根据内存调整，建议 1-5）
BATCH_SIZE = 10          # 每批处理数量（可根据需要调整）
RESULTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "2fa_results.txt")
# ===============================================

bit_api = BitBrowserAPI("http://127.0.0.1:54345")


def load_accounts_from_file():
    """从文件加载账号列表"""
    with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip()]
    
    accounts = []
    for line in lines:
        parts = line.split("----")
        if len(parts) >= 4:
            accounts.append({
                'email': parts[0].strip(),
                'password': parts[1].strip(),
                'recovery_email': parts[2].strip(),
                'twofa_key': parts[3].strip(),
            })
    return accounts


def cleanup_old_browsers():
    """清理比特浏览器中的旧窗口"""
    print("🧹 清理旧的浏览器窗口...")
    try:
        result = bit_api.list_browsers(page=0, page_size=100)
        browsers = result.get('data', {}).get('list', [])
        if browsers:
            for b in browsers:
                try:
                    bit_api.delete_browser(b['id'])
                except:
                    pass
            print(f"   已删除 {len(browsers)} 个旧窗口")
        else:
            print("   无旧窗口")
    except Exception as e:
        print(f"   清理失败（不影响后续）: {e}")


def create_browser_for_account(acc):
    """为单个账号创建浏览器窗口，返回 browser_id 或 None"""
    email = acc['email']
    try:
        remark = f"{acc['email']}----{acc['password']}----{acc['recovery_email']}----{acc['twofa_key']}"
        result = bit_api.create_browser(
            name=email.split('@')[0],
            remark=remark
        )
        if result.get('success'):
            browser_id = result.get('data', {}).get('id', '')
            if browser_id:
                return browser_id
    except Exception as e:
        print(f"   ❌ 创建窗口失败 [{email}]: {e}")
    return None


def delete_browser(browser_id):
    """删除单个浏览器窗口"""
    try:
        bit_api.delete_browser(browser_id)
    except:
        pass


async def process_single_account(acc, browser_id):
    """处理单个账号的2FA更改"""
    from google.backend.change_2fa_service import change_2fa_for_account
    from playwright.async_api import async_playwright
    
    email = acc['email']
    
    try:
        # 打开浏览器
        open_result = bit_api.open_browser(browser_id)
        if not open_result.get('success'):
            return {'email': email, 'success': False, 'message': f"打开浏览器失败: {open_result.get('msg','')}", 'new_2fa_key': None}
        
        ws_url = open_result.get('data', {}).get('ws', '')
        if not ws_url:
            return {'email': email, 'success': False, 'message': '无法获取WebSocket地址', 'new_2fa_key': None}
        
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(ws_url)
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = context.pages[0] if context.pages else await context.new_page()
            
            account_info = {
                'email': acc['email'],
                'password': acc['password'],
                'recovery_email': acc['recovery_email'],
                'twofa_key': acc['twofa_key'],
                'secret': acc['twofa_key'],
            }
            
            success, message, new_key = await change_2fa_for_account(page, account_info)
            
            await browser.close()
        
        # 关闭浏览器窗口
        try:
            bit_api.close_browser(browser_id)
        except:
            pass
        
        return {'email': email, 'success': success, 'message': message, 'new_2fa_key': new_key}
        
    except Exception as e:
        try:
            bit_api.close_browser(browser_id)
        except:
            pass
        return {'email': email, 'success': success if 'success' in dir() else False, 
                'message': f"异常: {e}", 'new_2fa_key': None}


async def process_batch(batch_accounts):
    """并发处理一批账号"""
    # 1. 为每个账号创建浏览器窗口
    tasks_with_browsers = []
    for acc in batch_accounts:
        browser_id = create_browser_for_account(acc)
        if browser_id:
            tasks_with_browsers.append((acc, browser_id))
            print(f"   ✅ [{acc['email']}] 窗口创建成功")
        else:
            print(f"   ❌ [{acc['email']}] 窗口创建失败，跳过")
        time.sleep(0.3)
    
    if not tasks_with_browsers:
        return []
    
    # 2. 并发执行2FA更改
    semaphore = asyncio.Semaphore(CONCURRENCY)
    
    async def limited_process(acc, bid):
        async with semaphore:
            return await process_single_account(acc, bid)
    
    tasks = [limited_process(acc, bid) for acc, bid in tasks_with_browsers]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    # 3. 处理异常结果
    processed_results = []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            processed_results.append({
                'email': tasks_with_browsers[i][0]['email'],
                'success': False,
                'message': f"异常: {r}",
                'new_2fa_key': None
            })
        else:
            processed_results.append(r)
    
    # 4. 删除这批的所有浏览器窗口
    print("   🧹 清理本批窗口...")
    for acc, bid in tasks_with_browsers:
        delete_browser(bid)
    
    return processed_results


def save_results(new_results):
    """保存结果到文件（合并已有结果）"""
    # 读取已有的成功结果
    existing_success = {}
    if os.path.exists(RESULTS_FILE):
        with open(RESULTS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "----FAILED" not in line and "----" in line:
                    parts = line.split("----")
                    if len(parts) >= 2:
                        existing_success[parts[0].strip()] = parts[1].strip()
    
    # 合并新结果
    for r in new_results:
        if r['success'] and r.get('new_2fa_key'):
            existing_success[r['email']] = r['new_2fa_key']
    
    # 收集所有失败（只保留本次失败的，不含已成功的）
    all_failed = [r for r in new_results if not r['success'] and r['email'] not in existing_success]
    
    success_count = len(existing_success)
    fail_count = len(all_failed)
    
    with open(RESULTS_FILE, "w", encoding="utf-8") as f:
        f.write(f"# 2FA更改结果 - {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"# 成功: {success_count}, 失败: {fail_count}\n\n")
        
        f.write("# === 成功的账号（新密钥） ===\n")
        for email, key in sorted(existing_success.items()):
            f.write(f"{email}----{key}\n")
        
        f.write("\n# === 失败的账号 ===\n")
        for r in all_failed:
            f.write(f"{r['email']}----FAILED----{r['message']}\n")
    
    # 导出完整账号（用新密钥替换旧密钥）
    export_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "accounts_new_2fa.txt")
    accounts = load_accounts_from_file()
    
    with open(export_file, "w", encoding="utf-8") as f:
        for acc in accounts:
            new_key = existing_success.get(acc['email'], acc['twofa_key'])
            f.write(f"{acc['email']}----{acc['password']}----{acc['recovery_email']}----{new_key}\n")
    
    print(f"\n📁 结果已保存到: {RESULTS_FILE}")
    print(f"📁 完整账号信息已导出到: {export_file}")


async def main_async():
    # 加载账号
    all_accounts = load_accounts_from_file()
    print(f"📄 读取到 {len(all_accounts)} 个账号")
    
    if not all_accounts:
        print("❌ 没有账号可处理")
        return
    
    # 读取已成功的账号（从上次的结果文件），避免重复处理
    already_succeeded = set()
    if os.path.exists(RESULTS_FILE):
        with open(RESULTS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "----FAILED" not in line and "----" in line:
                    email = line.split("----")[0].strip()
                    if email:
                        already_succeeded.add(email)
    
    if already_succeeded:
        print(f"⏭️ 跳过已成功的 {len(already_succeeded)} 个账号:")
        for e in sorted(already_succeeded):
            print(f"   ✅ {e}")
    
    accounts = [a for a in all_accounts if a['email'] not in already_succeeded]
    
    if not accounts:
        print("✅ 所有账号已处理完毕！")
        return
    
    print(f"📋 待处理: {len(accounts)} 个账号")
    
    # 检查比特浏览器
    try:
        bit_api.health_check()
        print("✅ 比特浏览器连接成功")
    except:
        print("❌ 无法连接比特浏览器！请确保已运行")
        return
    
    # 清理旧窗口
    cleanup_old_browsers()
    
    # 分批处理
    total_batches = (len(accounts) + BATCH_SIZE - 1) // BATCH_SIZE
    all_results = []
    
    for batch_idx in range(total_batches):
        start = batch_idx * BATCH_SIZE
        end = min(start + BATCH_SIZE, len(accounts))
        batch = accounts[start:end]
        
        print(f"\n{'='*60}")
        print(f"  📦 第 {batch_idx+1}/{total_batches} 批 ({len(batch)} 个账号)")
        print(f"  📧 {batch[0]['email']} ~ {batch[-1]['email']}")
        print(f"{'='*60}")
        
        batch_results = await process_batch(batch)
        all_results.extend(batch_results)
        
        # 打印本批结果
        batch_success = sum(1 for r in batch_results if r['success'])
        print(f"\n  📊 本批结果: ✅ {batch_success} / ❌ {len(batch_results)-batch_success}")
        
        for r in batch_results:
            status = "✅" if r['success'] else "❌"
            print(f"    {status} {r['email']}: {r['message']}")
            if r.get('new_2fa_key'):
                print(f"       🔑 新密钥: {r['new_2fa_key']}")
        
        # 批间等待（让比特浏览器完全释放资源）
        if batch_idx < total_batches - 1:
            print(f"\n  ⏳ 等待5秒后处理下一批...")
            await asyncio.sleep(5)
    
    # 总结果
    print(f"\n{'='*60}")
    print(f"  📊 总结果汇总")
    print(f"{'='*60}")
    success_count = sum(1 for r in all_results if r['success'])
    print(f"  ✅ 成功: {success_count}")
    print(f"  ❌ 失败: {len(all_results) - success_count}")
    print(f"  📋 总计: {len(all_results)}")
    
    # 保存结果
    save_results(all_results)


def main():
    print("╔══════════════════════════════════════════════════╗")
    print("║   🔑 批量更改 Google 2FA 密钥 (V2 分批处理版)   ║")
    print("╚══════════════════════════════════════════════════╝")
    print(f"  并发数: {CONCURRENCY} | 每批: {BATCH_SIZE} 个")
    print()
    
    DBManager.init_db()
    
    asyncio.run(main_async())
    
    print("\n✅ 全部完成！")


if __name__ == "__main__":
    main()
