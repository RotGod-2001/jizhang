"""
记账软件 - 后端服务
支持批量图片识别、收支记录管理
"""
import os
import json
import sqlite3
import re
import base64
import shutil
from datetime import datetime, date
from io import BytesIO
from functools import wraps

from flask import Flask, request, jsonify, render_template, g
from flask_cors import CORS
from PIL import Image, ImageStat
import numpy as np
import cv2

app = Flask(__name__)
CORS(app)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['DATABASE'] = os.path.join(os.path.dirname(__file__), 'data.db')
DB_PATH = app.config['DATABASE']  # 备份引用

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ---- 数据库 ----
def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
    return g.db

@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db:
        db.close()

def init_db():
    db = sqlite3.connect(app.config['DATABASE'])
    db.execute('''
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL CHECK(type IN ('income','expense')),
            amount REAL NOT NULL,
            category TEXT NOT NULL DEFAULT '其他',
            description TEXT DEFAULT '',
            date TEXT NOT NULL,
            source TEXT DEFAULT '手动',
            image_path TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now','localtime'))
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL CHECK(type IN ('income','expense')),
            name TEXT NOT NULL,
            icon TEXT DEFAULT '📋',
            color TEXT DEFAULT '#6366f1',
            sort_order INTEGER DEFAULT 0
        )
    ''')
    # 默认分类
    default_cats = [
        ('expense','餐饮','🍔','#ef4444',1),
        ('expense','交通','🚗','#f97316',2),
        ('expense','购物','🛒','#eab308',3),
        ('expense','住房','🏠','#22c55e',4),
        ('expense','娱乐','🎮','#3b82f6',5),
        ('expense','医疗','🏥','#ec4899',6),
        ('expense','教育','📚','#8b5cf6',7),
        ('expense','通讯','📱','#06b6d4',8),
        ('expense','服饰','👗','#f43f5e',9),
        ('expense','其他','📋','#6366f1',10),
        ('income','工资','💰','#22c55e',1),
        ('income','兼职','💼','#3b82f6',2),
        ('income','理财','📈','#8b5cf6',3),
        ('income','红包','🧧','#ef4444',4),
        ('income','其他','📋','#6366f1',5),
    ]
    # 先清空再插入，避免重复
    existing = db.execute('SELECT COUNT(*) FROM categories').fetchone()[0]
    if existing == 0:
        for cat in default_cats:
            db.execute('INSERT INTO categories(type,name,icon,color,sort_order) VALUES(?,?,?,?,?)', cat)
    db.commit()
    db.close()

init_db()

# ---- 图片识别引擎 ----
class ImageRecognizer:
    """批量图片识别引擎：OCR + 颜色分析 + 图标/Logo识别"""
    
    # 商户关键词映射
    MERCHANT_PATTERNS = {
        '餐饮': ['餐饮','餐厅','饭店','火锅','烧烤','咖啡','奶茶','面包','蛋糕','小吃','外卖','美团','饿了么',
                 '麦当劳','肯德基','星巴克','海底捞','西贝','喜茶','奈雪','瑞幸','必胜客','汉堡王',
                 '霸王茶姬','茶姬','茶百道','蜜雪冰城','古茗','沪上阿姨','一點點','益禾堂','书亦',
                 '限定联名杯','超大杯','联名','茶饮','奶茶店',
                 'restaurant','cafe','coffee','food','dining'],
        '交通': ['加油','加油站','中石化','中石油','高速','ETC','停车','停车费','地铁','公交','打车','滴滴','曹操',
                 '高德','哈啰','青桔','美团单车','神州','一嗨','出租车','机票','火车票','高铁','动车','12306',
                 'gas','parking','taxi','metro','bus'],
        '娱乐': ['电影','KTV','酒吧','剧本杀','密室','足浴','按摩','SPA','旅游','景点','门票','门票',
                 '酒店','携程','去哪儿','飞猪','迪士尼','环球','欢乐谷','刮刮乐','彩票','体彩','福彩',
                 'movie','hotel','travel','lottery'],
        '购物': ['超市','便利店','百货','商场','淘宝','京东','拼多多','天猫','苏宁','沃尔玛','家乐福',
                 '7-11','全家','罗森','屈臣氏','名创','无印','宜家','移动收银','收银','药妆',
                 'market','shop','store','mart'],
        '住房': ['房租','物业','水电','燃气','电费','水费','宽带','维修','装修','链家','贝壳',
                 'rent','utility','electricity'],
        '医疗': ['医院','诊所','药房','药店','体检','挂号','处方','医保','同仁堂','海王星辰',
                 'hospital','pharmacy','clinic','medical'],
        '教育': ['学费','培训','课程','书本','文具','考试','报名','学而思','新东方','得到','知乎',
                 'education','book','course','training'],
        '通讯': ['话费','流量','宽带','中国移动','中国联通','中国电信','phone','mobile'],
        '服饰': ['服装','鞋','包','饰品','优衣库','ZARA','H&M','耐克','阿迪','李宁','安踏',
                 '衣服','裤子','裙子','clothing','shoes','wear'],
        '工资': ['工资','薪资','薪酬','奖金','津贴','salary','wage','payroll','bonus'],
        '兼职': ['兼职','兼职收入','副业','稿费','咨询','freelance','part-time','consulting'],
        '理财': ['利息','分红','收益','基金','股票','理财','余额宝','零钱通','dividend','interest'],
        '红包': ['红包','转账','微信红包','支付宝红包','承诺券','承诺金'],
    }

    # UI 标签（识别时需要过滤）
    UI_LABELS = {
        '主页','设置','动态','账单','成员记账','返回','更多','确定','取消','发布',
        '查找账单','查询账单','查看','+','-','备注','头像','通知','拍照','相册','完成','下一步',
        'C','O','Q','P','B','T','F','Back','Home','Tap','Add','Menu',
        '生活开支','语音','键盘','发送','清空','删除','编辑','保存','关闭','确认',
        '添加','首页','我的','消息','通讯录','发现','视频','购物','游戏','订阅',
        '计入1人结余','计入1人支出','计入2人结余','计入2人支出','计入3人支出',
        '计人结余','计人支出','结余','分享','举报','回复','点赞','收藏',
        '更多','选项','编辑','详情','原文','译文','展开','收起','刷新','搜索',
        '付','收','新','旧','人','均','请输入','请选择','请稍候'
    }

    # 描述偏好词：包含这些词的文本更适合作为描述
    DESCRIPTION_KEYWORDS = [
        '霸王','茶姬','麦当劳','肯德基','星巴克','美团','饿了么','滴滴','淘宝','京东',
        '火车票','机票','高铁','动车','地铁','公交','出租','加油','停车',
        '医院','药房','药店','体检',
        '奶茶','咖啡','火锅','烧烤','饭店','餐厅','外卖',
        '酒店','电影','KTV','密室','剧本杀','刮刮乐','彩票',
        '超市','便利店','商场','淘宝','京东','天猫','拼多多',
        '房租','物业','电费','水费','燃气',
        '工资','薪资','兼职','红包','转账','承诺券',
        '学费','培训','课程','书本','文具',
        '话費','流量','充值','移动','联通','电信',
        '服装','衣服','裤子','裙子'
    ]

    def __init__(self):
        self.ocr_reader = None

    # 感知哈希用于图像去重
    def perceptual_hash(self, image, hash_size=16):
        """计算感知哈希 - 抗尺寸/压缩的小幅变化"""
        img = image.convert('L').resize((hash_size + 1, hash_size))
        pixels = np.array(img, dtype=np.float32)
        diff = pixels[:, 1:] > pixels[:, :-1]
        return diff.flatten()

    def hamming_distance(self, hash1, hash2):
        """汉明距离"""
        if hash1 is None or hash2 is None:
            return 999
        return int(np.sum(hash1 != hash2))

    def is_duplicate_image(self, image1, image2, threshold=8):
        """判断两张图是否近似（阈值越小越严格）"""
        h1 = self.perceptual_hash(image1)
        h2 = self.perceptual_hash(image2)
        return self.hamming_distance(h1, h2) < threshold

    def file_hash(self, filepath):
        """文件级哈希 - 完全相同图片快速检测"""
        import hashlib
        with open(filepath, 'rb') as f:
            return hashlib.md5(f.read()).hexdigest()

    def _get_ocr(self):
        if self.ocr_reader is None:
            try:
                import easyocr
                self.ocr_reader = easyocr.Reader(['ch_sim', 'en'], gpu=False, verbose=False)
                print("EasyOCR 初始化成功")
            except Exception as e:
                print(f"EasyOCR 不可用 (使用基础模式): {e}")
                self.ocr_reader = False
        return self.ocr_reader if self.ocr_reader is not False else None

    def analyze_color(self, image):
        """分析图片主色调，推断类别"""
        img = image.convert('RGB')
        # 缩放到小尺寸加快分析
        img_small = img.resize((100, 100))
        stat = ImageStat.Stat(img_small)
        r, g, b = stat.mean[:3]
        
        # 分析颜色特征
        colors = []
        # 提取主要颜色 - 使用量化
        img_quantized = img.quantize(colors=5)
        palette = img_quantized.getpalette()
        dominant_colors = []
        for i in range(5):
            idx = img_quantized.getcolors()[i][1] if i < len(img_quantized.getcolors()) else 0
            dominant_colors.append((
                palette[idx*3], palette[idx*3+1], palette[idx*3+2]
            ))
        
        # 根据主色调推测类别
        total_brightness = (r + g + b) / 3
        color_hint = ''
        if r > 180 and g < 100 and b < 100:
            color_hint = '可能包含红色Logo/品牌标识'
        elif g > 150 and r < 120:
            color_hint = '可能包含绿色品牌元素'
        elif b > 150 and r < 120:
            color_hint = '可能包含蓝色品牌元素'
        elif total_brightness > 200:
            color_hint = '明亮色调，可能是购物小票或收据'
        elif total_brightness < 80:
            color_hint = '暗色调图片'
        
        return {
            'dominant_rgb': (int(r), int(g), int(b)),
            'brightness': round(total_brightness, 1),
            'dominant_colors': dominant_colors,
            'hint': color_hint
        }

    def detect_icons_logos(self, image):
        """检测图片中的图标和Logo"""
        img_cv = cv2.cvtColor(np.array(image.convert('RGB')), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
        
        # 检测圆形（常见Logo形状）
        circles = cv2.HoughCircles(
            gray, cv2.HOUGH_GRADIENT, dp=1.2, minDist=50,
            param1=100, param2=30, minRadius=10, maxRadius=150
        )
        
        # 检测矩形（常见图标形状）
        edges = cv2.Canny(gray, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        rect_count = 0
        circle_count = 0
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area > 100:
                peri = cv2.arcLength(cnt, True)
                approx = cv2.approxPolyDP(cnt, 0.04 * peri, True)
                if len(approx) == 4:
                    rect_count += 1
                elif len(approx) >= 7:
                    circle_count += 1
        
        if circles is not None:
            circle_count += len(circles[0])
        
        icons_detected = []
        if circle_count > 0:
            icons_detected.append(f'检测到 {circle_count} 个圆形元素（可能是Logo/图标）')
        if rect_count > 0:
            icons_detected.append(f'检测到 {rect_count} 个矩形元素（可能是按钮/卡片）')
        
        # 检测二维码
        qr_detector = cv2.QRCodeDetector()
        try:
            data, _, _ = qr_detector.detectAndDecode(img_cv)
            if data:
                icons_detected.append(f'检测到二维码: {data[:50]}...')
        except:
            pass
        
        return {
            'circles': circle_count,
            'rectangles': rect_count,
            'icons_detected': icons_detected,
            'has_qr': bool(data) if 'data' in dir() else False
        }

    def recognize_text(self, image):
        """OCR识别图片中的文字"""
        reader = self._get_ocr()
        if reader is None:
            avg_color = ImageStat.Stat(image.resize((50,50)).convert('RGB')).mean
            return [{
                'text': f'[图片主色RGB: {int(avg_color[0])},{int(avg_color[1])},{int(avg_color[2])}]',
                'confidence': 0.5,
                'bbox': [[0,0],[100,0],[100,20],[0,20]]
            }]

        img_cv = cv2.cvtColor(np.array(image.convert('RGB')), cv2.COLOR_RGB2BGR)
        # 图像预处理 - 提高截图/账单识别效果
        gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
        # 自适应阈值增强对比
        enhanced = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 11, 2
        )

        results = reader.readtext(img_cv, detail=1)
        texts = []
        for bbox, text, confidence in results:
            if confidence > 0.25:
                # bbox计算中心y坐标
                center_y = (bbox[0][1] + bbox[2][1]) / 2
                center_x = (bbox[0][0] + bbox[2][0]) / 2
                texts.append({
                    'text': text,
                    'confidence': round(float(confidence), 3),
                    'bbox': [[int(p[0]), int(p[1])] for p in bbox],
                    'y': int(center_y),
                    'x': int(center_x),
                    'y_min': int(bbox[0][1]),
                    'y_max': int(bbox[2][1])
                })
        # 按y坐标排序（从上到下）
        texts.sort(key=lambda t: (t['y'], t['x']))
        return texts

    def parse_bill_transactions(self, texts, image_size):
        """解析账单类截图：一图多交易
        识别模式：用户头像[左] + 用户名[左] + 金额[右] + 描述[右] + 时间[下]
        """
        if not texts:
            return []

        W, H = image_size
        transactions = []

        # 1) 找到所有带 +/- 符号的金额文本（账单特征）
        # 严格要求：+ / - 必须在文本开头（避免日期中的-被误识别）
        amount_pattern = re.compile(r'^\s*([+-])\s*(\d+\.?\d{0,2})\s*$')
        amount_items = []
        for t in texts:
            m = amount_pattern.match(t['text'])
            if m:
                try:
                    val = float(m.group(2))
                    sign = m.group(1)
                    if val > 0 and val < 1000000:
                        amount_items.append({
                            'value': val,
                            'sign': sign,
                            'y': t['y'],
                            'x': t['x'],
                            'text': t['text']
                        })
                except:
                    pass

        # 2) 找时间文本
        time_pattern = re.compile(r'(今天|昨天|明天)?\s*(\d{1,2})[:：](\d{2})')
        date_pattern = re.compile(r'(\d{1,2})[-/月](\d{1,2})\s*(\d{1,2})[:：](\d{2})')
        date_items = []
        for t in texts:
            m1 = time_pattern.search(t['text'])
            if m1:
                date_str = m1.group(0)
                date_items.append({'date': date_str, 'y': t['y'], 'x': t['x']})
                continue
            m2 = date_pattern.search(t['text'])
            if m2:
                date_str = m2.group(0)
                date_items.append({'date': date_str, 'y': t['y'], 'x': t['x']})

        # 3) 排序金额
        sorted_amounts = sorted(amount_items, key=lambda a: a['y'])
        if not sorted_amounts:
            return []

        # 估算每条交易行高
        if len(sorted_amounts) > 1:
            gaps = [sorted_amounts[i+1]['y'] - sorted_amounts[i]['y']
                    for i in range(len(sorted_amounts)-1)]
            row_height = max(min(gaps), 200)  # 至少200px
        else:
            row_height = H / 6

        today = datetime.now()

        # 3.5) 扫描全图找锚点日期："今天"优先(与公历对齐)，其次完整日期，最后 MM-DD
        anchor_date = None
        full_date_pattern = re.compile(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})')
        md_date_pattern = re.compile(r'(\d{1,2})[-/月](\d{1,2})[日]?')
        for t in texts:
            txt = t['text']
            if '今天' in txt:
                anchor_date = today.strftime('%Y-%m-%d')
                break
            m = full_date_pattern.search(txt)
            if m:
                anchor_date = f'{int(m.group(1))}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
                break
            m = md_date_pattern.search(txt)
            if m:
                mm, dd = int(m.group(1)), int(m.group(2))
                yy = today.year
                if mm > today.month + 6:
                    yy -= 1
                anchor_date = f'{yy}-{mm:02d}-{dd:02d}'
                # 不 break，继续找更完整的日期

        for i, amt in enumerate(sorted_amounts):
            # 当前行Y范围：金额上下浮动
            y_top = amt['y'] - row_height * 0.2  # 顶部留少量
            y_bottom = amt['y'] + row_height * 0.9  # 向下延伸到下一行

            # 找该行的人名（与金额几乎同行，位置在左侧）
            person = ''
            candidates = []
            for t in texts:
                if abs(t['y'] - amt['y']) < 22 and t['x'] < W * 0.5:
                    txt = t['text'].strip()
                    # 纯人名特征：1-6个字符，不含数字和特殊符号
                    if 1 <= len(txt) <= 6 and not re.search(r'[\d+\-=.]', txt) and txt not in self.UI_LABELS:
                        candidates.append((abs(t['y'] - amt['y']), t))
            if candidates:
                candidates.sort(key=lambda x: x[0])
                person = candidates[0][1]['text']

            # 找描述：在金额下方区域，但排除人名和UI标签
            desc_candidates = []
            for t in texts:
                if 25 <= (t['y'] - amt['y']) <= int(row_height * 0.55):
                    txt = t['text'].strip()
                    if not txt:
                        continue
                    # 跳过金额本身
                    if amount_pattern.match(txt):
                        continue
                    # 跳过时间
                    if time_pattern.search(txt) or date_pattern.search(txt):
                        continue
                    # 跳过纯UI标签
                    if txt in self.UI_LABELS:
                        continue
                    # 跳过UI标签前缀（如"C备注"、"O查找账单"等单字母+中文）
                    if re.match(r'^[A-Z]\s*[\u4e00-\u9fa5]{1,4}$', txt):
                        continue
                    # 跳过包含"计入"、"结余"、"分享"等UI动作词
                    if any(ui in txt for ui in ['计入','结余','分享','举报','回复','点赞','>','<']):
                        continue
                    # 跳过纯数字/纯符号
                    if re.match(r'^[\d\s+\-=:：.,]+$', txt):
                        continue
                    # 跳过与金额同行的左侧文本（人名）
                    if abs(t['y'] - amt['y']) < 22 and t['x'] < W * 0.5:
                        if 1 <= len(txt) <= 6 and not re.search(r'[\d+\-=.]', txt):
                            continue
                    desc_candidates.append(t)

            # 选描述：优先选择含商户关键词的文本
            desc = ''
            if desc_candidates:
                def desc_score(t):
                    txt = t['text']
                    # 含商户关键词得分高
                    has_kw = any(kw in txt for kw in self.DESCRIPTION_KEYWORDS)
                    kw_bonus = 100 if has_kw else 0
                    # 包含中文字符
                    has_chinese = bool(re.search(r'[\u4e00-\u9fa5]', txt))
                    chinese_bonus = 20 if has_chinese else 0
                    # 包含纯数字（如订单号）扣分
                    has_long_digits = bool(re.search(r'\d{4,}', txt))
                    digit_penalty = -30 if has_long_digits else 0
                    return kw_bonus + chinese_bonus + digit_penalty + len(txt)

                desc_candidates.sort(key=desc_score, reverse=True)
                desc = desc_candidates[0]['text']

            # 时间：在金额下方、时间可能出现的位置
            time_text = ''
            for d in date_items:
                if int(row_height * 0.45) <= (d['y'] - amt['y']) <= int(row_height * 1.0):
                    time_text = d['date']
                    break

            # 兜底：查找金额下方最近的时间
            if not time_text:
                next_amount_y = sorted_amounts[i+1]['y'] if i+1 < len(sorted_amounts) else H
                for d in date_items:
                    if amt['y'] < d['y'] < next_amount_y:
                        time_text = d['date']
                        break

            date_str = self._normalize_date(time_text, today, anchor_date)

            # 收支类型
            trans_type = 'income' if amt['sign'] == '+' else 'expense'

            # 分类
            category = self._classify_by_text(desc + ' ' + person)

            # 描述整理
            if not desc and person:
                desc = f'{person}的{"收入" if trans_type=="income" else "支出"}'
            elif not desc:
                desc = '账单记录'

            # 清理描述中的UI标签前缀
            desc = re.sub(r'^[OCQPBT]+\s*', '', desc).strip()
            # 去除尾部UI符号
            desc = re.sub(r'\s*[<>]+\s*$', '', desc).strip()
            # 去除可能的前缀标点
            desc = re.sub(r'^[，。、：；,.\s]+', '', desc).strip()

            transactions.append({
                'type': trans_type,
                'amount': amt['value'],
                'category': category,
                'description': desc[:60],
                'person': person,
                'date': date_str,
                'time_text': time_text,
                'raw_text': amt['text']
            })

        return transactions

    def _normalize_date(self, time_text, today, anchor_date=None):
        """将 '今天 12:25' / '08-09 21:03' / '2026-08-11 09:39' 标准化为 YYYY-MM-DD HH:MM
        anchor_date: 同一张截图里识别到的基准日期(YYYY-MM-DD)，用于推测其他交易
        """
        if not time_text:
            return today.strftime('%Y-%m-%d %H:%M')

        # 提取时间 HH:MM（如果有）
        tm = re.search(r'(\d{1,2}):(\d{2})', time_text)
        time_part = f' {int(tm.group(1)):02d}:{tm.group(2)}' if tm else ''

        # 完整日期 YYYY-MM-DD / YYYY年MM月DD日 / YYYY/MM/DD（优先，避免被MM-DD误解析）
        m = re.search(r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日]?', time_text)
        if m:
            return f'{int(m.group(1))}-{int(m.group(2)):02d}-{int(m.group(3)):02d}{time_part}'

        # MM-DD HH:MM 或 MM月DD日
        m = re.search(r'(\d{1,2})[-/月](\d{1,2})[日]?', time_text)
        if m:
            mm, dd = int(m.group(1)), int(m.group(2))
            yy = today.year
            # 跨年：如果月份比当前大很多，可能是去年
            if mm > today.month + 6:
                yy -= 1
            return f'{yy}-{mm:02d}-{dd:02d}{time_part}'

        # 相对日期：今天 / 昨天 / 前天 / 明天
        from datetime import timedelta
        if '前天' in time_text:
            return (today - timedelta(days=2)).strftime('%Y-%m-%d') + time_part
        if '昨天' in time_text:
            return (today - timedelta(days=1)).strftime('%Y-%m-%d') + time_part
        if '明天' in time_text:
            return (today + timedelta(days=1)).strftime('%Y-%m-%d') + time_part
        if '今天' in time_text:
            # '今天' 与公历对齐，不受锚点影响
            return today.strftime('%Y-%m-%d') + time_part

        # 只有时间(HH:MM)：优先用截图内锚点日期，否则用今天
        if anchor_date:
            return anchor_date + time_part

        return today.strftime('%Y-%m-%d') + time_part

    def _classify_by_text(self, text):
        """根据文本智能推断分类"""
        if not text:
            return '其他'
        for cat, keywords in self.MERCHANT_PATTERNS.items():
            for kw in keywords:
                if kw.lower() in text.lower():
                    return cat
        return '其他'

    def extract_transaction_info(self, texts, image_size):
        """从OCR结果中提取交易信息（尝试多交易模式）"""
        # 优先尝试账单类多交易模式
        multi = self.parse_bill_transactions(texts, image_size)
        if multi:
            return {
                'mode': 'bill_multi',
                'transactions': multi,
                'main': multi[0]  # 第一条作为主交易
            }

        # 回退到单交易模式
        all_text = ' '.join([t['text'] for t in texts])

        amount = None
        amount_patterns = [
            r'¥\s*(\d+\.?\d*)',
            r'￥\s*(\d+\.?\d*)',
            r'合计\s*(\d+\.?\d*)',
            r'实付\s*(\d+\.?\d*)',
            r'(\d+\.\d{2})\s*元',
        ]
        for pattern in amount_patterns:
            matches = re.findall(pattern, all_text)
            if matches:
                try:
                    amount = float(matches[-1])
                    break
                except:
                    pass

        trans_type = 'expense'
        income_keywords = ['工资','收入','转入','收款','薪资','奖金','退款','入账']
        for kw in income_keywords:
            if kw in all_text:
                trans_type = 'income'
                break

        category = self._classify_by_text(all_text)

        today = datetime.now()
        date_str = today.strftime('%Y-%m-%d %H:%M')
        for t in texts:
            m = re.search(r'(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})[日]?\s*(\d{1,2}):(\d{2})?', t['text'])
            if m:
                date_str = m.group(1).replace('年','-').replace('月','-').replace('日','').replace('/', '-')
                if m.group(2) and m.group(3):
                    date_str += f' {int(m.group(2)):02d}:{m.group(3)}'
                break

        description = ''
        for t in texts:
            txt = t['text']
            if len(txt) >= 3 and not re.match(r'^[\d\.\s\-+*/%¥￥]+$', txt):
                if not description:
                    description = txt

        return {
            'mode': 'single',
            'transactions': [{
                'type': trans_type,
                'amount': amount,
                'category': category,
                'description': description[:50] if description else '图片识别记录',
                'date': date_str,
                'person': ''
            }],
            'main': {
                'type': trans_type,
                'amount': amount,
                'category': category,
                'description': description[:50] if description else '图片识别记录',
                'date': date_str,
                'person': ''
            }
        }

    def recognize_single(self, image_path):
        """识别单张图片"""
        try:
            image = Image.open(image_path)
            image = image.convert('RGB')
            image_size = image.size  # (W, H)

            # 颜色分析
            color_info = self.analyze_color(image)

            # 图标/Logo检测
            logo_info = self.detect_icons_logos(image)

            # OCR文字识别
            texts = self.recognize_text(image)

            # 提取交易信息（多交易模式）
            transaction = self.extract_transaction_info(texts, image_size)

            # 图片感知哈希
            phash = self.perceptual_hash(image)

            return {
                'success': True,
                'color_analysis': color_info,
                'logo_detection': logo_info,
                'ocr_texts': texts[:30],
                'transaction': transaction,
                'phash': phash.tolist() if hasattr(phash, 'tolist') else list(phash)
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

recognizer = ImageRecognizer()

# ---- API 路由 ----

@app.route('/')
def index():
    return render_template('index.html')

# 分类管理
@app.route('/api/categories', methods=['GET'])
def get_categories():
    db = get_db()
    rows = db.execute('SELECT * FROM categories ORDER BY type, sort_order').fetchall()
    cats = {}
    for r in rows:
        t = r['type']
        if t not in cats:
            cats[t] = []
        cats[t].append(dict(r))
    return jsonify(cats)


# 用户管理
@app.route('/api/users', methods=['GET'])
def get_users():
    db = get_db()
    rows = db.execute('SELECT * FROM users ORDER BY id').fetchall()
    return jsonify([dict(r) for r in rows])

@app.route('/api/users', methods=['POST'])
def add_user():
    data = request.json
    db = get_db()
    db.execute('INSERT INTO users(name,avatar,color) VALUES(?,?,?)',
               (data['name'], data.get('avatar','👤'), data.get('color','#6366f1')))
    db.commit()
    return jsonify({'id': db.execute('SELECT last_insert_rowid()').fetchone()[0]})

@app.route('/api/users/<int:user_id>', methods=['PUT'])
def update_user(user_id):
    data = request.json
    db = get_db()
    db.execute('UPDATE users SET name=?, avatar=?, color=? WHERE id=?',
               (data['name'], data.get('avatar','👤'), data.get('color','#6366f1'), user_id))
    db.commit()
    return jsonify({'message': '更新成功'})

@app.route('/api/users/<int:user_id>', methods=['DELETE'])
def delete_user(user_id):
    db = get_db()
    db.execute('UPDATE records SET user_id=NULL WHERE user_id=?', (user_id,))
    db.execute('DELETE FROM users WHERE id=?', (user_id,))
    db.commit()
    return jsonify({'message': '删除成功'})


# 账本管理
@app.route('/api/books', methods=['GET'])
def get_books():
    db = get_db()
    rows = db.execute('SELECT * FROM books ORDER BY sort_order, id').fetchall()
    return jsonify([dict(r) for r in rows])

@app.route('/api/books', methods=['POST'])
def add_book():
    data = request.json
    db = get_db()
    db.execute('INSERT INTO books(name,icon,color) VALUES(?,?,?)',
               (data['name'], data.get('icon','📒'), data.get('color','#6366f1')))
    db.commit()
    return jsonify({'id': db.execute('SELECT last_insert_rowid()').fetchone()[0]})

@app.route('/api/books/<int:book_id>', methods=['PUT'])
def update_book(book_id):
    data = request.json
    db = get_db()
    db.execute('UPDATE books SET name=?, icon=?, color=? WHERE id=?',
               (data['name'], data.get('icon','📒'), data.get('color','#6366f1'), book_id))
    db.commit()
    return jsonify({'message': '更新成功'})

@app.route('/api/books/<int:book_id>', methods=['DELETE'])
def delete_book(book_id):
    db = get_db()
    db.execute('UPDATE records SET book_id=NULL WHERE book_id=?', (book_id,))
    db.execute('DELETE FROM books WHERE id=?', (book_id,))
    db.commit()
    return jsonify({'message': '删除成功'})

@app.route('/api/categories', methods=['POST'])
def add_category():
    data = request.json
    db = get_db()
    db.execute(
        'INSERT INTO categories(type,name,icon,color,sort_order) VALUES(?,?,?,?,?)',
        (data['type'], data['name'], data.get('icon','📋'), data.get('color','#6366f1'), data.get('sort_order',0))
    )
    db.commit()
    return jsonify({'id': db.execute('SELECT last_insert_rowid()').fetchone()[0]})

@app.route('/api/categories/<int:cat_id>', methods=['PUT'])
def update_category(cat_id):
    data = request.json
    db = get_db()
    db.execute('UPDATE categories SET name=?, icon=?, color=? WHERE id=?',
               (data['name'], data.get('icon','📋'), data.get('color','#6366f1'), cat_id))
    db.commit()
    return jsonify({'message': '更新成功'})

@app.route('/api/categories/<int:cat_id>', methods=['DELETE'])
def delete_category(cat_id):
    db = get_db()
    # 1) 删除分类本身
    db.execute('DELETE FROM categories WHERE id=?', (cat_id,))
    # 2) 将使用该分类的记录归类为「其他」
    row = db.execute('SELECT type, name FROM categories WHERE id=?', (cat_id,)).fetchone()
    # 用 None 占位即可，app.py 没有其他表引用 categories.id（都是用 name）
    db.commit()
    return jsonify({'message': '删除成功，已使用该分类的记录保留原名'})

# 收支记录 CRUD
@app.route('/api/records', methods=['GET'])
def get_records():
    db = get_db()
    month = request.args.get('month', datetime.now().strftime('%Y-%m'))
    user_id = request.args.get('user_id', '')
    book_id = request.args.get('book_id', '')
    search = request.args.get('search', '')
    category = request.args.get('category', '')
    record_type = request.args.get('type', '')
    
    query = "SELECT r.*, u.name as user_name, u.avatar as user_avatar FROM records r LEFT JOIN users u ON r.user_id = u.id WHERE 1=1"
    params = []
    
    # month为空时显示全部
    if month:
        query += " AND r.date LIKE ?"
        params.append(f'{month}%')
    
    if search:
        query += " AND description LIKE ?"
        params.append(f'%{search}%')
    if category:
        query += " AND category = ?"
        params.append(category)
    if record_type:
        query += " AND type = ?"
        params.append(record_type)
    if user_id:
        query += " AND user_id = ?"
        params.append(int(user_id))
    if book_id:
        query += " AND book_id = ?"
        params.append(int(book_id))
    
    query += " ORDER BY date DESC, created_at DESC"
    rows = db.execute(query, params).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route('/api/records', methods=['POST'])
def add_record():
    data = request.json
    db = get_db()
    db.execute(
        'INSERT INTO records(type,amount,category,description,date,source,image_path,user_id,book_id) VALUES(?,?,?,?,?,?,?,?,?)',
        (data['type'], data['amount'], data.get('category','其他'),
         data.get('description',''), data['date'],
         data.get('source','手动'), data.get('image_path',''),
         data.get('user_id'), data.get('book_id'))
    )
    db.commit()
    record_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
    return jsonify({'id': record_id, 'message': '记录成功'})

@app.route('/api/records/<int:record_id>', methods=['PUT'])
def update_record(record_id):
    data = request.json
    db = get_db()
    db.execute(
        'UPDATE records SET type=?, amount=?, category=?, description=?, date=?, user_id=?, book_id=? WHERE id=?',
        (data['type'], data['amount'], data.get('category','其他'),
         data.get('description',''), data['date'],
         data.get('user_id'), data.get('book_id'), record_id)
    )
    db.commit()
    return jsonify({'message': '更新成功'})

@app.route('/api/records/<int:record_id>/move', methods=['PUT'])
def move_record(record_id):
    """快速移动记录到指定账本"""
    data = request.json
    db = get_db()
    db.execute('UPDATE records SET book_id=? WHERE id=?',
               (data.get('book_id'), record_id))
    db.commit()
    return jsonify({'message': '已移动'})

@app.route('/api/records/<int:record_id>', methods=['DELETE'])
def delete_record(record_id):
    db = get_db()
    # 删除关联图片（沙盒环境下 os.remove 可能失败，忽略）
    row = db.execute('SELECT image_path FROM records WHERE id=?', (record_id,)).fetchone()
    if row and row['image_path']:
        img_path = os.path.join(app.config['UPLOAD_FOLDER'], row['image_path'])
        if os.path.exists(img_path):
            try:
                os.remove(img_path)
            except OSError:
                # 沙盒环境下回收站不可用，重命名绕过
                try:
                    os.rename(img_path, img_path + '.deleted')
                except OSError:
                    pass
    db.execute('DELETE FROM records WHERE id=?', (record_id,))
    db.commit()
    return jsonify({'message': '删除成功'})

# 统计
@app.route('/api/stats', methods=['GET'])
def get_stats():
    db = get_db()
    month = request.args.get('month', datetime.now().strftime('%Y-%m'))
    book_id = request.args.get('book_id', '')
    user_id = request.args.get('user_id', '')
    range_type = request.args.get('range', 'month')

    if range_type == 'all':
        month_filter, month_param = "", ""
    elif range_type == 'year':
        month_filter, month_param = "AND date LIKE ?", f"{datetime.now().strftime('%Y')}%"
    else:
        month_filter = "AND date LIKE ?" if month else ""
        month_param = f'{month}%' if month else ""
    book_id = request.args.get('book_id', '')
    user_filter = ''
    if user_id:
        user_filter += ' AND user_id = ?'
    if book_id:
        user_filter += ' AND book_id = ?'

    def _params(base=None):
        params = []
        if base is not None:
            params.append(base)
        elif month_param:
            params.append(month_param)
        if user_id:
            params.append(int(user_id))
        if book_id:
            params.append(int(book_id))
        return tuple(params)
    
    # 月度汇总
    summary = db.execute(f'''
        SELECT type, SUM(amount) as total, COUNT(*) as count
        FROM records WHERE 1=1 {month_filter} {user_filter}
        GROUP BY type
    ''', _params()).fetchall()
    
    # 分类统计
    cat_stats = db.execute(f'''
        SELECT category, type, SUM(amount) as total, COUNT(*) as count
        FROM records WHERE 1=1 {month_filter} {user_filter}
        GROUP BY category, type
        ORDER BY total DESC
    ''', _params()).fetchall()
    
    # 最近6个月趋势
    from datetime import datetime as dt
    trends = []
    for i in range(5, -1, -1):
        m = dt.now().month - i
        y = dt.now().year
        if m <= 0:
            m += 12
            y -= 1
        month_str = f'{y}-{m:02d}'
        filter_sql = "AND date LIKE ?" if range_type != 'all' else ""
        row = db.execute(f'''
            SELECT type, COALESCE(SUM(amount),0) as total
            FROM records WHERE 1=1 {filter_sql} {user_filter}
            GROUP BY type
        ''', _params(f'{month_str}%') if range_type != 'all' else _params()).fetchall()
        income = next((r['total'] for r in row if r['type']=='income'), 0)
        expense = next((r['total'] for r in row if r['type']=='expense'), 0)
        trends.append({'month': month_str, 'income': income, 'expense': expense})
    
    return jsonify({
        'summary': [dict(r) for r in summary],
        'category_stats': [dict(r) for r in cat_stats],
        'trends': trends
    })

# 批量图片识别
@app.route('/api/recognize', methods=['POST'])
def recognize_images():
    if 'images' not in request.files:
        return jsonify({'error': '未上传图片'}), 400

    files = request.files.getlist('images')
    if len(files) > 20:
        return jsonify({'error': '单次最多识别20张图片'}), 400

    results = []
    saved_records = []
    duplicate_skipped = []
    seen_hashes = []  # (filename, phash, file_hash)

    for file in files:
        if file.filename == '':
            continue
        if not file.filename.lower().endswith(('.png','.jpg','.jpeg','.gif','.bmp','.webp')):
            continue

        # 保存文件
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S%f')
        ext = os.path.splitext(file.filename)[1]
        filename = f'{timestamp}_{len(results)}{ext}'
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        # 执行识别
        result = recognizer.recognize_single(filepath)
        result['filename'] = filename
        result['original_name'] = file.filename
        result['file_hash'] = recognizer.file_hash(filepath)

        # 图像去重检测
        is_dup = False
        dup_of = None
        try:
            image = Image.open(filepath).convert('RGB')
            current_phash = recognizer.perceptual_hash(image)
            for prev_name, prev_phash, prev_fhash in seen_hashes:
                # 文件级哈希完全相同
                if prev_fhash == result['file_hash']:
                    is_dup = True
                    dup_of = prev_name
                    break
                # 感知哈希相近（汉明距离 < 8）
                if prev_phash is not None and current_phash is not None:
                    dist = recognizer.hamming_distance(current_phash, prev_phash)
                    if dist < 8:
                        is_dup = True
                        dup_of = prev_name
                        break
            seen_hashes.append((filename, current_phash, result['file_hash']))
        except Exception as e:
            print(f'去重检测异常: {e}')

        result['is_duplicate'] = is_dup
        result['duplicate_of'] = dup_of

        if is_dup:
            duplicate_skipped.append({
                'filename': filename,
                'original_name': file.filename,
                'duplicate_of': dup_of
            })
            results.append(result)
            continue

        results.append(result)

        # 不再自动保存，改为标记与已有记录的重复关系
        if result.get('success') and result['transaction'].get('transactions'):
            db = get_db()
            for t in result['transaction']['transactions']:
                if t.get('amount'):
                    t['conflict_with'] = _check_duplicate_record(db, t)
                    t['selected'] = not bool(t['conflict_with'])  # 非重复的默认勾选
                    saved_records.append({
                        'filename': filename,
                        'type': t['type'],
                        'amount': t['amount'],
                        'category': t['category'],
                        'description': t['description'],
                        'date': t['date'],
                        'person': t.get('person', ''),
                        'conflict_with': t['conflict_with'],
                        'selected': t['selected']
                    })

    db = get_db()
    db.commit()

    # 对保存的记录内部去重
    seen_sig = set()
    deduped_records = []
    for r in saved_records:
        # 完全一致跳过（同一图片内OCR重复）
        sig = (round(r['amount'], 2), r['date'], r['description'])
        if sig in seen_sig:
            continue
        seen_sig.add(sig)
        deduped_records.append(r)

    # 内部交叉查重：同一批内金额+日期+类型相同的视为兄弟重复
    # 分配 group_id 让前端实现组内单选
    conflict_group = 0
    for i in range(len(deduped_records)):
        if deduped_records[i].get('conflict_with') or deduped_records[i].get('internal_conflict'):
            continue
        group_members = [i]
        for j in range(len(deduped_records)):
            if i == j or deduped_records[j].get('conflict_with') or deduped_records[j].get('internal_conflict'):
                continue
            a, b = deduped_records[i], deduped_records[j]
            if (abs(a['amount'] - b['amount']) < 0.01 and
                a['date'] == b['date'] and
                a['type'] == b['type'] and
                a['description'] != b['description']):
                group_members.append(j)

        if len(group_members) > 1:
            conflict_group += 1
            # 自动选第一个（描述最长的优先）
            group_records = [(idx, deduped_records[idx]) for idx in group_members]
            group_records.sort(key=lambda x: (-len(x[1].get('description','')), -x[1].get('amount',0)))
            for rank, (idx, rec) in enumerate(group_records):
                deduped_records[idx]['internal_conflict'] = True
                deduped_records[idx]['conflict_group'] = conflict_group
                deduped_records[idx]['conflict_group_total'] = len(group_members)
                # 默认选描述最长的第一条，其余不选
                deduped_records[idx]['selected'] = (rank == 0)

    return jsonify({
        'total': len(results),
        'effective_count': len(results) - len(duplicate_skipped),
        'duplicate_count': len(duplicate_skipped),
        'duplicates': duplicate_skipped,
        'recognized_count': len(deduped_records),
        'results': results,
        'saved_records': deduped_records
    })


def _check_duplicate_record(db, transaction):
    """检查交易是否与已有记录重复，返回冲突记录信息"""
    amount = round(transaction.get('amount', 0), 2)
    date = transaction.get('date', '')
    desc = transaction.get('description', '')
    category = transaction.get('category', '')

    # 精确匹配：同金额、同日期、描述/分类相近
    existing = db.execute(
        '''SELECT id, type, amount, category, description, date 
           FROM records 
           WHERE ABS(amount - ?) < 0.01 AND date = ? AND 
                 (description LIKE ? OR category = ?)
           LIMIT 1''',
        (amount, date, f'%{desc[:6]}%', category)
    ).fetchone()

    if existing:
        return {
            'id': existing['id'],
            'type': existing['type'],
            'amount': existing['amount'],
            'category': existing['category'],
            'description': existing['description'],
            'date': existing['date']
        }

    # 宽松匹配：同金额、同日期、同类型
    existing = db.execute(
        '''SELECT id, type, amount, category, description, date 
           FROM records 
           WHERE ABS(amount - ?) < 0.01 AND date = ? AND type = ?
           LIMIT 1''',
        (amount, date, transaction.get('type', 'expense'))
    ).fetchone()

    if existing:
        return {
            'id': existing['id'],
            'type': existing['type'],
            'amount': existing['amount'],
            'category': existing['category'],
            'description': existing['description'],
            'date': existing['date']
        }

    return None


# 确认保存选中的识别记录
@app.route('/api/recognize/save', methods=['POST'])
def save_selected_records():
    data = request.json
    records = data.get('records', [])
    filename = data.get('filename', '')
    db = get_db()

    saved = 0
    skipped = 0
    for r in records:
        if r.get('selected'):
            date = r.get('date', '')
            if ' ' not in date:
                date = _infer_time(r.get('description',''), r.get('category',''), r['type'], date)
            db.execute(
                'INSERT INTO records(type,amount,category,description,date,source,image_path,book_id) VALUES(?,?,?,?,?,?,?,?)',
                (r['type'], r['amount'], r['category'],
                 r['description'], date, '图片识别', filename,
                 r.get('book_id'))
            )
            saved += 1
        else:
            skipped += 1

    db.commit()
    return jsonify({'saved': saved, 'skipped': skipped, 'message': f'保存 {saved} 条，跳过 {skipped} 条'})


# 局域网信息
@app.route('/api/lan-info')
def lan_info():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        lan_ip = s.getsockname()[0]
    except:
        lan_ip = '127.0.0.1'
    finally:
        s.close()

    return jsonify({
        'lan_ip': lan_ip,
        'port': 5000,
        'url': f'http://{lan_ip}:5000',
        'local_url': 'http://localhost:5000',
        'tip': f'手机连接同一WiFi后，浏览器打开 http://{lan_ip}:5000'
    })


# 文档导入（CSV / Excel）
@app.route('/api/import', methods=['POST'])
def import_file():
    if 'file' not in request.files:
        return jsonify({'error': '未上传文件'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': '文件名为空'}), 400

    ext = os.path.splitext(file.filename)[1].lower()
    records = []
    errors = []

    try:
        if ext == '.csv':
            import csv, io
            content = file.read().decode('utf-8-sig')
            reader = csv.DictReader(io.StringIO(content))
            # 对CSV也做表头映射
            headers = reader.fieldnames or []
            header_map = _detect_headers([str(h).strip() for h in headers])
            for row_num, row in enumerate(reader, 1):
                # 映射中文表头到英文字段
                mapped = {}
                for k, v in row.items():
                    key = header_map.get(k.strip(), k.strip())
                    mapped[key] = v
                parsed = _parse_import_row(mapped, row_num)
                if parsed.get('error'):
                    errors.append(f'第{row_num}行: {parsed["error"]}')
                elif parsed.get('amount'):
                    records.append(parsed)

        elif ext in ('.xlsx', '.xls'):
            import openpyxl
            wb = openpyxl.load_workbook(file, data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                return jsonify({'error': '工作表为空'}), 400

            # 智能定位表头行：需要匹配2+关键字，且不是"期间/名称/创建/提示"等元数据
            header_row_idx = 0
            header_keywords = ['交易时间','日期','金额','订单号','商户','交易说明','备注']
            skip_meta = ['期间','名称','创建时间','特别提示','请勿']
            for i, row in enumerate(rows):
                row_text = ' '.join([str(v) if v else '' for v in row])
                if any(kw in row_text for kw in skip_meta):
                    continue
                match_count = sum(1 for kw in header_keywords if kw in row_text)
                if match_count >= 3:
                    header_row_idx = i
                    break

            headers = [str(h).strip() if h else '' for h in rows[header_row_idx]]
            header_map = _detect_headers(headers)
            
            # 检测是否支付宝分离格式（收入金额和支出金额分列）
            income_col = next((i for i, h in enumerate(headers) if '收入' in h and '金额' in h), None)
            expense_col = next((i for i, h in enumerate(headers) if '支出' in h and '金额' in h), None)
            is_split_amount = income_col is not None and expense_col is not None

            for row_num, row in enumerate(rows[header_row_idx+1:], header_row_idx+2):
                # 将每个单元格转为字符串
                cells = [str(v) if v is not None else '' for v in row]
                
                if is_split_amount:
                    # 支付宝分离格式：收入/支出分列
                    income_val = cells[income_col].strip() if income_col < len(cells) else ''
                    expense_val = cells[expense_col].strip() if expense_col < len(cells) else ''
                    
                    if income_val and income_val != '0' and income_val != '0.00':
                        trans_type, amount_str = 'income', income_val
                    elif expense_val and expense_val != '0' and expense_val != '0.00':
                        trans_type, amount_str = 'expense', expense_val
                    else:
                        continue  # 跳过空行
                else:
                    trans_type, amount_str = None, None
                
                # 构建映射后的字段
                values = {}
                for i in range(len(headers)):
                    if i < len(cells):
                        key = header_map.get(headers[i], headers[i])
                        values[key] = cells[i]

                # 附加支付宝分离格式的金额和类型
                if is_split_amount:
                    # 日期映射
                    time_col = next((i for i, h in enumerate(headers) if '交易时间' in h or '时间' in h or '日期' in h), None)
                    if time_col is not None and time_col < len(cells):
                        values['date'] = cells[time_col]
                    # 描述映射
                    desc_col = next((i for i, h in enumerate(headers) if '交易说明' in h or '说明' in h or '摘要' in h), None)
                    if desc_col is not None and desc_col < len(cells):
                        values['description'] = cells[desc_col]
                    # 备注
                    remark_col = next((i for i, h in enumerate(headers) if '备注' in h), None)
                    if remark_col is not None and remark_col < len(cells) and cells[remark_col]:
                        values['description'] = values.get('description','') + (' ' + cells[remark_col] if values.get('description') else cells[remark_col])
                    # 操作人
                    person_col = next((i for i, h in enumerate(headers) if '操作人' in h or '昵称' in h), None)
                    if person_col is not None and person_col < len(cells) and cells[person_col]:
                        values['person'] = cells[person_col]
                    values['type'] = trans_type
                    values['amount'] = amount_str
                    values['category'] = values.get('category', '')

                parsed = _parse_import_row(values, row_num)
                if parsed.get('error'):
                    errors.append(f'第{row_num}行: {parsed["error"]}')
                elif parsed.get('amount'):
                    # 附加人员信息
                    if values.get('person'):
                        parsed['person'] = values['person']
                    records.append(parsed)

        else:
            return jsonify({'error': f'不支持的文件格式: {ext}，请使用 CSV 或 Excel'}), 400

    except Exception as e:
        return jsonify({'error': f'解析失败: {str(e)}'}), 500

    # 与已有记录交叉查重
    db = get_db()
    for r in records:
        r['conflict_with'] = _check_duplicate_record(db, r)
        r['selected'] = not bool(r['conflict_with'])

    return jsonify({
        'records': records,
        'count': len(records),
        'new_count': sum(1 for r in records if not r.get('conflict_with')),
        'conflict_count': sum(1 for r in records if r.get('conflict_with')),
        'errors': errors
    })


@app.route('/api/import/save', methods=['POST'])
def save_imported_records():
    data = request.json
    records = data.get('records', [])
    db = get_db()
    saved = skipped = 0
    for r in records:
        if r.get('selected') and r.get('amount'):
            date = r.get('date', '')
            if ' ' not in date:
                date = _infer_time(r.get('description',''), r.get('category',''), r['type'], date)
            db.execute(
                'INSERT INTO records(type,amount,category,description,date,source,book_id) VALUES(?,?,?,?,?,?,?)',
                (r['type'], r['amount'], r.get('category', '其他'), r.get('description', ''), date, '文档导入', r.get('book_id'))
            )
            saved += 1
        else:
            skipped += 1
    db.commit()
    return jsonify({'saved': saved, 'skipped': skipped, 'message': f'导入 {saved} 条，跳过 {skipped} 条'})


def _detect_headers(headers):
    """自动识别表头映射"""
    mapping = {}
    for h in headers:
        hl = h.lower()
        if any(kw in hl for kw in ['金额','amount','money','¥','￥','金额(元)','消费金额']):
            mapping[h] = 'amount'
        elif any(kw in hl for kw in ['日期','date','时间','time','交易时间']):
            mapping[h] = 'date'
        elif any(kw in hl for kw in ['描述','desc','remark','备注','说明','摘要','用途','商户','交易对方']):
            mapping[h] = 'description'
        elif any(kw in hl for kw in ['分类','类型','类别','category','cat','项目']):
            mapping[h] = 'category'
        elif any(kw in hl for kw in ['收支','type','方向','收支类型','收/支']):
            mapping[h] = 'type'
    return mapping


def _parse_import_row(row, row_num):
    """解析导入行"""
    amount_str = str(row.get('amount', '')).strip().replace(',', '').replace('¥', '').replace('￥', '').replace('元', '')
    description = str(row.get('description', '')).strip()
    date_str = str(row.get('date', '')).strip()
    category = str(row.get('category', '')).strip()
    type_str = str(row.get('type', '')).strip()

    # 解析金额
    amount = None
    try:
        amount = abs(float(amount_str))
    except:
        pass

    if not amount or amount <= 0:
        return {'error': f'金额无效: {amount_str}'}

    # 解析日期（保留时分，精确到分钟）
    date = datetime.now().strftime('%Y-%m-%d %H:%M')
    date_patterns = [
        (r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日]?\s*(\d{1,2}):(\d{2})',
         lambda m: f'{m[1]}-{int(m[2]):02d}-{int(m[3]):02d} {int(m[4]):02d}:{m[5]}'),
        (r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})[日]?',
         lambda m: f'{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}'),
        (r'(\d{4})(\d{2})(\d{2})',
         lambda m: f'{m[1]}-{m[2]}-{m[3]}'),
    ]
    for pat, fmt in date_patterns:
        m = re.search(pat, date_str)
        if m:
            date = fmt(m)
            break

    # 解析类型
    trans_type = 'expense'
    type_lower = type_str.lower()
    income_hints = ['收入','进账','入账','存入','转入','income','收','+']
    expense_hints = ['支出','出账','消费','支','付','expense','-','付款']
    for hint in income_hints:
        if hint in type_lower:
            trans_type = 'income'
            break
    for hint in expense_hints:
        if hint in type_lower:
            trans_type = 'expense'
            break
    # 金额正负判断
    if amount_str.startswith('+'):
        trans_type = 'income'
    elif amount_str.startswith('-'):
        trans_type = 'expense'

    # 分类推断
    if not category:
        category = recognizer._classify_by_text(description)

    # 无时间信息时，用逻辑推测时分
    if ' ' not in date:
        date = _infer_time(description, category, trans_type, date)

    return {
        'type': trans_type,
        'amount': amount,
        'category': category or '其他',
        'description': description or '导入记录',
        'date': date
    }


def _infer_time(description, category, trans_type, date_str=''):
    """根据描述/类别/类型推测交易时间，返回 'YYYY-MM-DD HH:MM' 或 None（无信息时不推测）"""
    desc = description or ''
    cat = category or ''
    # 已有日期，无时间则补时分
    if date_str and ' ' not in date_str:
        date_str = date_str
    elif date_str:
        return date_str  # 已有时间，不用推测

    # 时间关键词 → 具体时分
    time_hints = [
        # 餐饮
        (['早餐','早饭','早点'], '07:30'),
        (['午餐','午饭','中饭'], '12:00'),
        (['晚餐','晚饭','夜宵','烧烤','火锅','晚餐'], '18:30'),
        (['外卖','奶茶','咖啡','下午茶'], '15:00'),
        # 交通通勤
        (['地铁','公交','打车','滴滴','出租车','通勤'], '08:30'),
        (['高铁','火车','机票','航班','动车','飞机'], '10:00'),
        (['加油','停车','高速费','过路费'], '09:00'),
        # 购物
        (['淘宝','京东','拼多多','网购','天猫','下单'], '20:00'),
        (['超市','便利店','菜市场','买菜'], '18:00'),
        # 娱乐
        (['电影','影院','KTV','酒吧','网吧','游戏','健身房'], '19:30'),
        # 收入类
        (['工资','薪资','奖金','加班费'], '09:00'),
        (['兼职','外快','劳务'], '18:00'),
        (['红包','转账','收款'], '12:00'),
        (['理财','利息','收益','基金','股票'], '09:30'),
        (['退款','退货','返现'], '14:00'),
    ]
    for keywords, time_str in time_hints:
        if any(kw in desc for kw in keywords):
            return f'{date_str} {time_str}'

    # 类别兜底
    cat_hints = {
        '餐饮': '12:00', '交通': '08:30', '购物': '18:00',
        '娱乐': '19:30', '工资': '09:00', '理财': '09:30',
        '红包': '12:00', '医疗': '10:00', '教育': '09:00',
        '住房': '09:00', '通讯': '12:00', '服饰': '18:00',
        '其他': '12:00',
    }
    if cat in cat_hints:
        return f'{date_str} {cat_hints[cat]}'

    # 完全无信息：收入默认早9点，支出默认中午
    default_time = '09:00' if trans_type == 'income' else '12:00'
    return f'{date_str} {default_time}'


@app.route('/api/records/fix-times', methods=['POST'])
def fix_record_times():
    """批量修复：为只有日期没有时间的记录推测时间"""
    db = get_db()
    rows = db.execute("SELECT id, date, description, category, type FROM records WHERE date NOT LIKE '% %'").fetchall()
    updated = 0
    for r in rows:
        new_date = _infer_time(r['description'], r['category'], r['type'], r['date'])
        if new_date and new_date != r['date']:
            db.execute('UPDATE records SET date=? WHERE id=?', (new_date, r['id']))
            updated += 1
    db.commit()
    return jsonify({'message': f'已修复 {updated} 条记录的时间', 'updated': updated})


# 批量删除记录
@app.route('/api/records/batch', methods=['DELETE'])
def batch_delete_records():
    data = request.json
    ids = data.get('ids', [])
    if not ids:
        return jsonify({'error': '未指定记录ID'}), 400

    db = get_db()
    placeholders = ','.join(['?' for _ in ids])
    db.execute(f'DELETE FROM records WHERE id IN ({placeholders})', ids)
    db.commit()

    return jsonify({'deleted': len(ids), 'message': f'成功删除 {len(ids)} 条记录'})

# 查看上传的图片
@app.route('/uploads/<filename>')
def uploaded_file(filename):
    from flask import send_from_directory
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# 数据备份与导出导入
BACKUP_DIR = os.path.join(os.path.dirname(__file__), 'backups')

@app.route('/api/backup', methods=['POST'])
def create_backup():
    """创建数据库备份"""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_name = f'backup_{timestamp}.db'
    backup_path = os.path.join(BACKUP_DIR, backup_name)
    shutil.copy2(DB_PATH, backup_path)
    # 清理旧备份，只保留最近10个
    files = sorted(os.listdir(BACKUP_DIR))
    while len(files) > 10:
        os.remove(os.path.join(BACKUP_DIR, files.pop(0)))
    return jsonify({'message': f'备份成功: {backup_name}', 'name': backup_name})

@app.route('/api/backups', methods=['GET'])
def list_backups():
    """列出所有备份"""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    files = []
    for f in sorted(os.listdir(BACKUP_DIR), reverse=True):
        path = os.path.join(BACKUP_DIR, f)
        files.append({
            'name': f,
            'size': os.path.getsize(path),
            'time': datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d %H:%M')
        })
    return jsonify(files)

@app.route('/api/backups/<name>', methods=['DELETE'])
def delete_backup(name):
    path = os.path.join(BACKUP_DIR, name)
    if os.path.exists(path):
        os.remove(path)
    return jsonify({'message': '已删除'})

@app.route('/api/export', methods=['GET'])
def export_all_data():
    """导出全部数据为JSON"""
    db = get_db()
    tables = ['records', 'categories', 'users', 'books']
    data = {}
    for tbl in tables:
        try:
            rows = db.execute(f'SELECT * FROM {tbl}').fetchall()
            data[tbl] = [dict(r) for r in rows]
        except:
            data[tbl] = []
    return jsonify(data)

@app.route('/api/import/full', methods=['POST'])
def import_full_data():
    """导入JSON数据覆盖当前数据库"""
    data = request.json
    if not data:
        return jsonify({'error': '无数据'}), 400
    db = get_db()
    # 先备份
    os.makedirs(BACKUP_DIR, exist_ok=True)
    shutil.copy2(DB_PATH, os.path.join(BACKUP_DIR, f'auto_before_import_{datetime.now().strftime("%Y%m%d_%H%M%S")}.db'))
    try:
        for tbl, rows in data.items():
            if not rows:
                continue
            cols = list(rows[0].keys())
            placeholders = ','.join(['?' for _ in cols])
            cols_str = ','.join(cols)
            for row in rows:
                vals = [row.get(c) for c in cols]
                db.execute(f'INSERT OR REPLACE INTO {tbl}({cols_str}) VALUES({placeholders})', vals)
        db.commit()
        return jsonify({'message': f'导入成功'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# 启动时自动备份
def auto_backup():
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        shutil.copy2(DB_PATH, os.path.join(BACKUP_DIR, f'auto_startup_{timestamp}.db'))
        # 每小时自动备份一次（简化版：启动时执行一次）
    except:
        pass

auto_backup()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
