import pandas as pd
import datetime
import os


def calculate_fifo_aging_optimized(file_path):
    target_date = datetime.datetime.now()
    print(f"计算截止日期: {target_date.strftime('%Y-%m-%d')}")

    # --- 1. 检查文件是否存在 ---
    if not os.path.exists(file_path):
        return f"错误：找不到文件 -> {file_path}"

    # --- 2. 分块读取数据 (绕过文件大小限制) ---
    print("开始分块读取文件...")

    # 只读取需要的列，减少内存压力 (请根据实际CSV表头调整这些名称)
    # 假设列名是: Item No., Description, Posting Date, Quantity, Entry Type
    # 如果不确定列名，可以去掉 usecols 参数，但内存占用会大一些
    req_cols = ['Item No.', 'Description', 'Posting Date', 'Quantity']

    chunk_list = []
    try:
        # chunksize=2000 表示每次只读2000行，这样每次读取的数据量远小于 2.56M
        for chunk in pd.read_csv(file_path, chunksize=2000, usecols=lambda c: c in req_cols):
            chunk_list.append(chunk)

        # 将所有小块拼成一个大表
        df = pd.concat(chunk_list, ignore_index=True)
        print(f"读取成功！共读取 {len(df)} 行数据。")

    except Exception as e:
        return f"读取过程中发生错误: {str(e)}"

    # --- 3. 数据清洗 ---
    # 日期转换逻辑
    def convert_excel_date(serial):
        try:
            if isinstance(serial, str) and '-' in serial:
                return pd.to_datetime(serial)
            return datetime.datetime(1899, 12, 30) + datetime.timedelta(days=float(serial))
        except:
            return pd.NaT

    if 'Posting Date' in df.columns:
        df['Posting Date'] = df['Posting Date'].apply(convert_excel_date)

    # 确保数量是数字
    df['Quantity'] = pd.to_numeric(df['Quantity'], errors='coerce').fillna(0)

    # --- 4. FIFO 核心逻辑 (与之前相同) ---
    print("正在计算当前库存...")
    inventory_summary = df.groupby('Item No.')['Quantity'].sum().reset_index()
    active_items = inventory_summary[inventory_summary['Quantity'] > 0].set_index('Item No.')['Quantity'].to_dict()

    print(f"需要分析 {len(active_items)} 个有库存的物料，正在倒推库龄...")

    # 筛选入库记录并倒序排列
    inbound_df = df[df['Quantity'] > 0].copy()
    inbound_df = inbound_df.sort_values(by=['Item No.', 'Posting Date'], ascending=[True, False])

    aging_results = []

    for item_no, stock_qty in active_items.items():
        remaining_qty = stock_qty

        # 获取该物料的所有入库记录
        item_moves = inbound_df[inbound_df['Item No.'] == item_no]
        # 获取描述（取第一条记录的描述）
        desc = item_moves.iloc[0]['Description'] if not item_moves.empty else "Unknown"

        for _, row in item_moves.iterrows():
            if remaining_qty <= 0:
                break

            move_qty = row['Quantity']
            move_date = row['Posting Date']

            allocated_qty = min(remaining_qty, move_qty)

            # 计算天数
            age_days = (target_date - move_date).days if pd.notnull(move_date) else 999

            aging_results.append({
                'Item No.': item_no,
                'Description': desc,
                'Age Days': age_days,
                'Qty': allocated_qty
            })
            remaining_qty -= allocated_qty

        # 异常处理：如果有库存但找不到入库记录
        if remaining_qty > 0:
            aging_results.append({
                'Item No.': item_no,
                'Description': desc,
                'Age Days': 999,  # 未知/期初
                'Qty': remaining_qty
            })

    # --- 5. 生成透视表 ---
    result_df = pd.DataFrame(aging_results)
    if result_df.empty:
        return pd.DataFrame()

    def get_bucket(days):
        if days <= 30:
            return '0-30 Days'
        elif days <= 60:
            return '31-60 Days'
        elif days <= 90:
            return '61-90 Days'
        elif days <= 180:
            return '91-180 Days'
        elif days <= 360:
            return '181-360 Days'
        else:
            return '> 360 Days'

    result_df['Aging Bucket'] = result_df['Age Days'].apply(get_bucket)

    pivot_report = result_df.pivot_table(
        index=['Item No.', 'Description'],
        columns='Aging Bucket',
        values='Qty',
        aggfunc='sum',
        fill_value=0
    )

    pivot_report['Total Inventory'] = pivot_report.sum(axis=1)

    # 排序列
    desired_order = ['0-30 Days', '31-60 Days', '61-90 Days', '91-180 Days', '181-360 Days', '> 360 Days',
                     'Total Inventory']
    existing_cols = [c for c in desired_order if c in pivot_report.columns]
    return pivot_report[existing_cols]


# --- 执行代码 ---
# 请务必使用 r'' 格式的路径，防止 Windows 路径报错
file_path = 'stock move.csv'

report = calculate_fifo_aging_optimized(file_path)

if isinstance(report, pd.DataFrame):
    print("\n--- 计算完成，前10行结果 ---")
    print(report.head(10))

    # 设置保存路径为 CSV
    output_path = r'C:\Users\fengz\Documents\FIFO_Aging_Report.csv'

    try:
        # 重点修改：这里要用 to_csv，不能用 to_excel
        # encoding='utf_8_sig' 是为了防止 Excel 打开中文乱码
        report.to_csv(output_path, encoding='utf_8_sig')

        print(f"\n结果已保存至: {output_path}")
        print("提示：您可以直接双击该 CSV 文件，它会用 Excel 打开。")
    except Exception as e:
        print(f"\n保存失败: {e}")
else:
    print("出错:", report)