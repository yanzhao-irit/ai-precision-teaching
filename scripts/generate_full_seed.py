"""
Génère un jeu de données complet et cohérent pour tester l'app :
  - data/人工智能基础第1章单元测试.xlsx   (60 questions, 15 KP différents)
  - data/class_export.xlsx               (30 étudiants, notes, progression)
  - data/student_answers.zip             (30 fichiers .doc, réponses variées)

Les KP utilisés correspondent EXACTEMENT aux labels du knowledge_graph.xlsx
pour que le lien Neo4j fonctionne.
"""
import random, zipfile, io, os, sys
from pathlib import Path

random.seed(2024)

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
except ImportError:
    import subprocess; subprocess.check_call([sys.executable, "-m", "pip", "install", "openpyxl"])
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)

# ── KP list — labels MUST match knowledge_graph.xlsx node labels EXACTLY ──────
#    (sinon l'overlay performance ne se mappe pas sur les nœuds Neo4j)
KPS = [
    # AII
    ("智能的概念与特征",               "AII"),
    ("人工智能的定义",                  "AII"),
    ("图灵测试与强/弱人工智能",         "AII"),
    ("人工智能发展史（三次浪潮）",      "AII"),
    ("人工智能主要学派（符号主义/连接主义/行为主义）", "AII"),
    # ML / DL — l'ordre doit suivre le contenu des questions (index // 4)
    ("机器学习定义与基本任务划分",     "ML"),   # Q20-23 apprentissage supervisé (ML-010)
    ("过拟合与欠拟合",                 "ML"),   # Q24-27 sur/sous-apprentissage (ML-210)
    ("损失函数与代价函数",             "ML"),   # Q28-31 fonctions de perte (ML-190)
    ("梯度下降法",                     "DL"),   # Q32-35 descente de gradient (DL-050)
    ("决策树",                         "ML"),   # Q36-39 arbres de décision (ML-110)
    ("支持向量机（SVM）",              "ML"),   # Q40-43 SVM (ML-150)
    ("集成学习思想（Bagging/Boosting）", "ML"), # Q44-47 forêts/ensembles (ML-120)
    ("多层感知机结构与前向传播",       "DL"),   # Q48-51 structure NN (DL-030)
    ("激活函数",                       "DL"),   # Q52-55 fonctions d'activation (DL-020)
    ("反向传播算法与链式法则",         "DL"),   # Q56-59 rétropropagation (DL-060)
]

# ── 60 questions (4 per KP, mix of types) ────────────────────────────────────
def make_questions():
    qs = []
    templates = [
        # (type_cn, stem, correct, explanation, difficulty, options[])
        # AII-010 智能的概念与特征
        ("单选题", "下列哪项不属于智能体的基本特征？",
         "C", "速度快慢不是智能体核心特征，感知、推理、学习才是。", "易",
         ["感知环境", "推理决策", "运行速度快", "自主学习"]),
        ("判断题", "智能是指生物体具有感知、推理和学习等能力，人工智能是对这些能力的机器模拟。",
         "√", "定义正确。", "易", []),
        ("单选题", "以下哪项最能体现机器智能的本质？",
         "B", "适应性是智能的核心。", "中",
         ["高速运算", "环境适应与自主决策", "存储海量数据", "精确复制人类行为"]),
        ("单选题", "智能体与普通程序的根本区别在于？",
         "A", "智能体能在环境变化时自主调整行为。", "中",
         ["自主性与适应性", "运行速度更快", "使用更多内存", "由人类编写代码"]),

        # AII-020 人工智能的定义
        ("单选题", "以下哪位学者最早系统提出人工智能（Artificial Intelligence）这一术语？",
         "B", "1956年达特茅斯会议，麦卡锡提出AI术语。", "易",
         ["图灵", "麦卡锡", "明斯基", "香农"]),
        ("判断题", "人工智能的目标是让机器完全复制人类意识。",
         "×", "AI目标是模拟智能行为，不必复制意识。", "中", []),
        ("单选题", "人工智能的核心研究目标是？",
         "C", "AI旨在让机器展现智能行为，不局限于某一应用。", "易",
         ["让计算机运算更快", "减少程序员工作量", "使机器能展现类人智能行为", "完全替代人类劳动"]),
        ("单选题", "下列关于AI定义描述正确的是？",
         "D", "AI是对人类智能功能的模拟，涵盖学习推理等。", "中",
         ["AI等于机器人学", "AI只研究视觉识别", "AI仅限于专家系统", "AI研究如何让机器模拟人类智能"]),

        # AII-030 图灵测试
        ("单选题", "图灵测试的核心判断依据是？",
         "A", "图灵测试通过人机对话判断机器是否能表现出人类水平的智能。", "易",
         ["机器能否在对话中被人类误认为是人", "机器能否打赢国际象棋", "机器能否自主学习新技能", "机器能否理解图像"]),
        ("判断题", "通过图灵测试即证明机器拥有意识。",
         "×", "图灵测试只测试对话表现，不等于拥有意识（中文房间论证）。", "中", []),
        ("单选题", "强人工智能与弱人工智能的关键区别是？",
         "B", "强AI具有通用自主意识；弱AI只能完成特定任务。", "中",
         ["强AI计算速度更快", "强AI具有通用自主意识，弱AI只能完成特定任务", "强AI不需要数据训练", "弱AI比强AI更危险"]),
        ("单选题", "目前所有实用的AI系统（如ChatGPT）属于？",
         "C", "现有AI均属于弱AI/专用AI。", "易",
         ["强人工智能", "超人工智能", "弱人工智能（专用AI）", "通用人工智能"]),

        # AII-040 三次浪潮
        ("单选题", "人工智能第一次发展浪潮（1950-60s）主要以什么为核心？",
         "A", "早期AI以符号推理和专家系统为主。", "中",
         ["符号主义推理与专家系统", "神经网络", "大数据与深度学习", "强化学习"]),
        ("单选题", "推动AI第三次浪潮的主要技术驱动力是？",
         "D", "大数据+算力+深度学习共同驱动了第三次浪潮。", "中",
         ["符号推理", "专家系统", "遗传算法", "大数据、算力增长与深度学习"]),
        ("判断题", "AlphaGo战胜人类围棋冠军标志着AI第三次浪潮的高峰时刻之一。",
         "√", "2016年AlphaGo是深度学习时代里程碑。", "易", []),
        ("单选题", "AI的冬天（AI Winter）指的是？",
         "B", "AI冬天指AI研究资金枯竭、进展停滞的时期。", "中",
         ["AI系统遭遇低温故障", "AI研究热情和投资大幅减退的低谷期", "AI芯片短缺时期", "AI被政府禁止研究的时期"]),

        # AII-050 三大学派
        ("单选题", "连接主义（Connectionism）的代表技术是？",
         "C", "连接主义以神经网络模拟大脑连接为核心。", "易",
         ["谓词逻辑", "决策树", "人工神经网络", "遗传算法"]),
        ("单选题", "符号主义（Symbolism）认为智能的本质是？",
         "A", "符号主义认为智能 = 符号操作和逻辑推理。", "中",
         ["对符号的逻辑操作和推理", "神经元之间的连接权重", "行为强化与环境反馈", "数据统计规律"]),
        ("判断题", "行为主义强调智能来自于主体与环境交互的强化过程。",
         "√", "行为主义（Behaviorism）核心是环境反馈与强化。", "中", []),
        ("单选题", "深度学习属于哪个学派的延伸？",
         "B", "深度学习是连接主义（神经网络）的最新发展。", "易",
         ["符号主义", "连接主义", "行为主义", "进化主义"]),

        # ML-监督学习
        ("单选题", "监督学习与无监督学习的核心区别是？",
         "A", "监督学习使用带标签数据；无监督学习不使用标签。", "易",
         ["是否使用带标签的训练数据", "模型复杂度不同", "计算资源需求不同", "是否需要GPU"]),
        ("单选题", "以下哪项任务属于监督学习？",
         "C", "分类任务（垃圾邮件）是典型监督学习。", "易",
         ["聚类客户群体", "发现数据异常", "垃圾邮件分类", "降维可视化"]),
        ("判断题", "在监督学习中，测试集标签不应在训练阶段使用。",
         "√", "使用测试集标签会造成数据泄露，结果无效。", "中", []),
        ("单选题", "监督学习中的标签（Label）指的是？",
         "B", "标签是模型要学习预测的目标值。", "易",
         ["输入特征向量", "训练数据的目标输出值", "模型权重参数", "验证集大小"]),

        # ML-过拟合
        ("单选题", "过拟合（Overfitting）最直接的表现是？",
         "B", "过拟合：训练误差低，但测试误差高。", "中",
         ["训练误差和测试误差都高", "训练误差低但测试误差高", "训练误差高但测试误差低", "两者误差相等"]),
        ("单选题", "以下哪项技术可以有效缓解过拟合？",
         "D", "Dropout随机丢弃神经元，是正则化手段之一。", "中",
         ["增加模型参数", "减少训练数据", "去掉验证集", "使用Dropout正则化"]),
        ("判断题", "欠拟合（Underfitting）说明模型过于复杂，需要简化。",
         "×", "欠拟合是模型太简单，需要增加复杂度或特征。", "中", []),
        ("单选题", "用于检测过拟合的最常用方法是？",
         "A", "在独立验证集上评估是标准做法。", "易",
         ["在独立验证集/测试集上评估性能", "增加迭代次数", "使用更大的学习率", "删除所有正则化项"]),

        # ML-损失函数
        ("单选题", "均方误差（MSE）损失函数最常用于哪类任务？",
         "A", "MSE适合回归任务（预测连续值）。", "易",
         ["回归任务", "二分类任务", "多分类任务", "聚类任务"]),
        ("单选题", "交叉熵损失（Cross-Entropy Loss）主要用于？",
         "B", "交叉熵是分类任务的标准损失函数。", "易",
         ["线性回归", "分类任务", "聚类任务", "降维"]),
        ("判断题", "损失函数的值越小，模型在训练集上的预测越准确。",
         "√", "损失函数衡量预测与真实值的差距，越小越好。", "易", []),
        ("单选题", "以下哪项会导致损失函数无法有效优化？",
         "C", "学习率过大会导致梯度震荡甚至发散。", "难",
         ["使用批量梯度下降", "使用适当的正则化", "学习率设置过大导致震荡", "使用验证集早停"]),

        # ML-梯度下降
        ("单选题", "梯度下降法更新参数的方向是？",
         "B", "梯度的反方向是损失减小最快的方向。", "易",
         ["梯度方向", "梯度的反方向", "随机方向", "二阶导数方向"]),
        ("单选题", "随机梯度下降（SGD）与批量梯度下降（BGD）的主要区别是？",
         "A", "SGD每次只用一个样本，更新频繁但噪声大。", "中",
         ["SGD每次用一个样本更新，BGD用全部样本", "SGD速度更慢", "BGD内存需求更小", "两者完全相同"]),
        ("判断题", "学习率（Learning Rate）过小会导致模型收敛极慢。",
         "√", "学习率过小每步更新量极小，收敛需要大量迭代。", "中", []),
        ("单选题", "Adam优化器相比SGD的主要优势是？",
         "C", "Adam自适应调整每个参数的学习率。", "难",
         ["Adam不需要反向传播", "Adam不需要设置学习率", "Adam自适应调整各参数学习率，收敛更稳", "Adam只适用于小数据集"]),

        # ML-决策树
        ("单选题", "决策树中用于衡量特征分裂质量的常用指标是？",
         "B", "信息增益（ID3）和基尼系数（CART）是常用标准。", "中",
         ["均方误差", "信息增益或基尼系数", "准确率", "F1分数"]),
        ("判断题", "决策树深度越大，模型越容易过拟合。",
         "√", "深度过大的决策树会记住训练数据的噪声。", "中", []),
        ("单选题", "剪枝（Pruning）在决策树中的作用是？",
         "A", "剪枝去除冗余节点，降低过拟合风险。", "中",
         ["减少模型复杂度防止过拟合", "增加决策树深度", "提高训练速度", "增加特征数量"]),
        ("单选题", "CART算法生成的决策树是？",
         "C", "CART生成二叉树（每次分裂成两支）。", "难",
         ["多叉树，按信息增益分裂", "随机森林", "二叉树，使用基尼系数", "线性分类器"]),

        # ML-SVM
        ("单选题", "支持向量机（SVM）的核心思想是？",
         "B", "SVM最大化类别间的间隔（Margin）。", "中",
         ["最小化训练误差", "最大化分类间隔", "最大化训练样本数", "最小化模型参数"]),
        ("单选题", "SVM中核函数（Kernel Function）的作用是？",
         "A", "核函数将数据映射到高维使线性不可分问题变为可分。", "难",
         ["将非线性问题映射到高维空间使其线性可分", "减少训练时间", "增加支持向量数量", "替代梯度下降"]),
        ("判断题", "SVM只能用于二分类问题，无法处理多分类任务。",
         "×", "SVM可通过OvO或OvR策略扩展到多分类。", "中", []),
        ("单选题", "以下哪项是SVM的支持向量（Support Vectors）？",
         "C", "支持向量是距离分类超平面最近的样本点。", "中",
         ["所有训练样本", "被错误分类的样本", "距分类超平面最近的样本", "随机选择的样本子集"]),

        # ML-随机森林
        ("单选题", "随机森林（Random Forest）的基本思想是？",
         "A", "随机森林=多棵决策树+投票/平均（集成学习）。", "易",
         ["训练多棵决策树并综合其预测结果", "只训练一棵非常深的决策树", "使用随机特征替代决策树", "随机丢弃训练样本"]),
        ("单选题", "Bagging与Boosting的核心区别是？",
         "B", "Bagging并行训练弱学习器；Boosting串行并关注错误样本。", "难",
         ["Bagging速度更慢", "Bagging并行训练，Boosting串行且关注错误样本", "Boosting不使用决策树", "两者完全相同"]),
        ("判断题", "随机森林中每棵树使用全部特征进行训练。",
         "×", "随机森林每棵树随机选取特征子集，增加多样性。", "中", []),
        ("单选题", "集成学习能提升性能的根本原因是？",
         "C", "多个弱学习器相互补偿错误，集成后偏差和方差均降低。", "难",
         ["使用了更多数据", "每个模型都很强", "多个弱学习器互补，集成降低偏差和方差", "使用了更复杂的数学"]),

        # DL-神经网络结构
        ("单选题", "多层感知机（MLP）中隐藏层的作用是？",
         "B", "隐藏层提取输入的非线性特征表示。", "易",
         ["直接输出预测结果", "学习输入数据的非线性特征表示", "存储原始训练数据", "计算损失函数"]),
        ("单选题", "神经网络中权重（Weight）代表什么？",
         "A", "权重决定了上一层神经元对下一层的影响强度。", "易",
         ["神经元之间连接的强度", "神经元的激活状态", "网络层数", "学习率大小"]),
        ("判断题", "深度神经网络（DNN）一定比浅层网络效果好。",
         "×", "层数过多会导致梯度消失，且并非所有任务需要深网络。", "难", []),
        ("单选题", "全连接层（FC Layer）的每个神经元连接到？",
         "D", "全连接层每个神经元与上一层所有神经元相连。", "易",
         ["随机选取的几个神经元", "同层的相邻神经元", "下一层的所有神经元", "上一层的所有神经元"]),

        # DL-激活函数
        ("单选题", "ReLU激活函数的数学定义是？",
         "B", "ReLU(x) = max(0, x)，负值置零。", "易",
         ["f(x) = 1/(1+e^(-x))", "f(x) = max(0, x)", "f(x) = tanh(x)", "f(x) = x²"]),
        ("单选题", "Sigmoid激活函数的输出范围是？",
         "A", "Sigmoid将输入压缩到(0,1)区间。", "易",
         ["(0, 1)", "(-1, 1)", "(-∞, +∞)", "(0, +∞)"]),
        ("判断题", "ReLU函数能有效缓解深层网络中的梯度消失问题。",
         "√", "ReLU正区间梯度恒为1，缓解了梯度消失。", "中", []),
        ("单选题", "在输出层用于多分类任务，通常使用哪个激活函数？",
         "C", "Softmax将输出归一化为概率分布，适合多分类。", "中",
         ["ReLU", "Sigmoid", "Softmax", "Tanh"]),

        # DL-反向传播
        ("单选题", "反向传播算法（Backpropagation）的作用是？",
         "A", "反向传播通过链式法则计算各层参数的梯度。", "中",
         ["计算各层参数相对于损失函数的梯度", "前向传播计算预测值", "初始化网络权重", "选择激活函数"]),
        ("单选题", "梯度消失（Vanishing Gradient）问题常见于？",
         "B", "使用Sigmoid/Tanh的深层网络梯度逐层缩小至消失。", "难",
         ["使用ReLU激活的浅层网络", "使用Sigmoid的深层网络，梯度逐层缩小", "批归一化层", "Dropout层"]),
        ("判断题", "反向传播需要前向传播的结果来计算梯度。",
         "√", "反向传播依赖前向传播存储的中间激活值。", "中", []),
        ("单选题", "批归一化（Batch Normalization）的主要作用是？",
         "C", "BN加速训练收敛，缓解内部协变量偏移。", "难",
         ["替代激活函数", "减少网络参数数量", "加速训练并缓解内部协变量偏移", "增大学习率上限"]),
    ]
    return templates


QUESTIONS = make_questions()

# ── 1. Question Bank ──────────────────────────────────────────────────────────
print("生成题库...")
wb_q = openpyxl.Workbook()
ws = wb_q.active
ws.title = "Sheet1"

header = ["序号", "题目类型", "题目编号", "大题题干", "选项数量", "章节",
          "正确答案", "答案解析", "难易度", "知识点", "建议分数", "选项数",
          "选项A", "选项B", "选项C", "选项D"]
ws.append(header)
for cell in ws[1]:
    cell.font = Font(bold=True)
    cell.fill = PatternFill("solid", fgColor="BDD7EE")

# Map question index to KP (4 questions per KP, 15 KPs = 60 questions)
for i, (type_cn, stem, correct, explanation, diff, options) in enumerate(QUESTIONS):
    kp_label, domain = KPS[i // 4]
    opt_count = len(options)
    row = [i+1, type_cn, f"Q{i+1:03d}", stem, opt_count, 1,
           correct, explanation, diff, kp_label, 2.0, opt_count]
    row += options + [""] * (4 - len(options))
    ws.append(row)

qbank_path = DATA / "人工智能基础第1章单元测试.xlsx"
wb_q.save(qbank_path)
print(f"  ✅ {qbank_path.name} ({len(QUESTIONS)} questions)")

# ── 2. Students ───────────────────────────────────────────────────────────────
STUDENTS = [
    ("U001", "张伟",   "20240001", "工学院", "计算机系", "人工智能", "AI2401", 2024),
    ("U002", "李娜",   "20240002", "工学院", "计算机系", "人工智能", "AI2401", 2024),
    ("U003", "王芳",   "20240003", "工学院", "软件工程", "软件工程", "SE2401", 2024),
    ("U004", "刘洋",   "20240004", "工学院", "软件工程", "软件工程", "SE2401", 2024),
    ("U005", "陈静",   "20240005", "工学院", "计算机系", "数据科学", "DS2401", 2024),
    ("U006", "杨磊",   "20240006", "工学院", "计算机系", "数据科学", "DS2401", 2024),
    ("U007", "赵敏",   "20240007", "工学院", "软件工程", "人工智能", "AI2401", 2024),
    ("U008", "黄佳",   "20240008", "工学院", "计算机系", "人工智能", "AI2401", 2024),
    ("U009", "周鑫",   "20240009", "工学院", "软件工程", "软件工程", "SE2401", 2024),
    ("U010", "吴雪",   "20240010", "工学院", "计算机系", "数据科学", "DS2401", 2024),
    ("U011", "郑宇",   "20240011", "工学院", "计算机系", "人工智能", "AI2401", 2024),
    ("U012", "孙丽",   "20240012", "工学院", "软件工程", "数据科学", "DS2401", 2024),
    ("U013", "马超",   "20240013", "工学院", "计算机系", "软件工程", "SE2401", 2024),
    ("U014", "胡月",   "20240014", "工学院", "软件工程", "人工智能", "AI2401", 2024),
    ("U015", "林峰",   "20240015", "工学院", "计算机系", "数据科学", "DS2401", 2024),
    ("U016", "刘强",   "20240016", "工学院", "计算机系", "人工智能", "AI2402", 2024),
    ("U017", "王霞",   "20240017", "工学院", "软件工程", "软件工程", "SE2402", 2024),
    ("U018", "李明",   "20240018", "工学院", "计算机系", "数据科学", "DS2402", 2024),
    ("U019", "张华",   "20240019", "工学院", "软件工程", "人工智能", "AI2402", 2024),
    ("U020", "陈阳",   "20240020", "工学院", "计算机系", "软件工程", "SE2402", 2024),
    ("U021", "杨帆",   "20240021", "工学院", "软件工程", "数据科学", "DS2402", 2024),
    ("U022", "赵琳",   "20240022", "工学院", "计算机系", "人工智能", "AI2402", 2024),
    ("U023", "黄涛",   "20240023", "工学院", "软件工程", "软件工程", "SE2402", 2024),
    ("U024", "周婷",   "20240024", "工学院", "计算机系", "数据科学", "DS2402", 2024),
    ("U025", "吴刚",   "20240025", "工学院", "软件工程", "人工智能", "AI2402", 2024),
    ("U026", "郑丽",   "20240026", "工学院", "计算机系", "数据科学", "DS2402", 2024),
    ("U027", "孙浩",   "20240027", "工学院", "软件工程", "软件工程", "SE2402", 2024),
    ("U028", "马艳",   "20240028", "工学院", "计算机系", "人工智能", "AI2402", 2024),
    ("U029", "胡杰",   "20240029", "工学院", "软件工程", "数据科学", "DS2402", 2024),
    ("U030", "林雨",   "20240030", "工学院", "计算机系", "软件工程", "SE2402", 2024),
]

# Per-student "mastery" profile (affects answer correctness)
def student_profile(idx):
    """Return per-KP accuracy for a student (0-1)."""
    base = random.uniform(0.45, 0.85)
    # Some students are weak on ML/DL KPs
    weak_ml = idx % 5 == 0
    weak_dl = idx % 7 == 0
    weak_aai = idx % 3 == 0
    profiles = {}
    for j, (kp_label, domain) in enumerate(KPS):
        acc = base
        if domain == "ML" and weak_ml:  acc -= 0.25
        if domain == "DL" and weak_dl:  acc -= 0.30
        if domain == "AII" and weak_aai: acc -= 0.20
        acc = max(0.15, min(0.98, acc + random.gauss(0, 0.08)))
        profiles[kp_label] = acc
    return profiles

PROFILES = [student_profile(i) for i in range(len(STUDENTS))]

# ── 3. Class Export ──────────────────────────────────────────────────────────
print("生成班级导出...")
wb_c = openpyxl.Workbook()
ws_sp = wb_c.active
ws_sp.title = "学生学习进度详情"

ws_sp.merge_cells("A1:N1")
ws_sp["A1"] = "人工智能基础 - 学生学习进度详情"
ws_sp["A1"].font = Font(bold=True, size=13)
ws_sp["A1"].alignment = Alignment(horizontal="center")
ws_sp.merge_cells("A2:N2")
ws_sp["A2"] = "课程编号：AI101   学期：2024-春"

headers_sp = ["外部UID","姓名","学号","学院","院系","专业","班级","入学年份",
              "任务完成/总数","","","讨论次数","章节访问数","学习状态"]
for col, h in enumerate(headers_sp, 1):
    c = ws_sp.cell(row=3, column=col, value=h)
    c.font = Font(bold=True)
    c.fill = PatternFill("solid", fgColor="D9E1F2")

for s in STUDENTS:
    uid, name, sno, school, dept, major, cls, year = s
    done = random.randint(4, 12); total = 12
    disc = random.randint(2, 20); visits = random.randint(10, 60)
    status = random.choices(["学习中","活跃","不活跃"], weights=[0.5,0.35,0.15])[0]
    ws_sp.append([uid, name, sno, school, dept, major, cls, year,
                  f"{done}/{total}", "", "", disc, visits, status])

ws_cg = wb_c.create_sheet("综合成绩")
ws_cg.merge_cells("A1:I1")
ws_cg["A1"] = "人工智能基础 - 综合成绩"
ws_cg["A1"].font = Font(bold=True, size=13)
ws_cg["A1"].alignment = Alignment(horizontal="center")
ws_cg.merge_cells("A2:I2")
ws_cg["A2"] = "课程编号：AI101   学期：2024-春"
for col, h in enumerate(["序号","姓名","学号","学院","院系","专业","班级","作业成绩(100%)","综合成绩"], 1):
    c = ws_cg.cell(row=3, column=col, value=h)
    c.font = Font(bold=True)
    c.fill = PatternFill("solid", fgColor="E2EFDA")

for i, (s, prof) in enumerate(zip(STUDENTS, PROFILES), 1):
    uid, name, sno, school, dept, major, cls, year = s
    avg_acc = sum(prof.values()) / len(prof)
    hw = round(max(40, min(100, avg_acc * 100 + random.gauss(0, 5))), 1)
    final = round(max(40, min(100, avg_acc * 100 + random.gauss(-3, 8))), 1)
    ws_cg.append([i, name, sno, school, dept, major, cls, hw, final])

class_path = DATA / "class_export.xlsx"
wb_c.save(class_path)
print(f"  ✅ {class_path.name} ({len(STUDENTS)} étudiants)")

# ── 4. Student Answers (.doc Word 2003 XML) ──────────────────────────────────
print("生成学生作答...")

TITLE = "人工智能基础第1章单元测试"

def make_doc(student, profile):
    uid, name, sno, school, dept, major, cls, year = student
    total = 0.0
    q_blocks = []
    for i, (type_cn, stem, correct, explanation, diff, options) in enumerate(QUESTIONS):
        kp_label, domain = KPS[i // 4]
        acc = profile[kp_label]
        is_correct = random.random() < acc

        if type_cn == "判断题":
            right = "√" if correct == "√" else "×"
            wrong = "×" if correct == "√" else "√"
            student_ans = right if is_correct else wrong
            correct_ans = right
            block = (
                f"<w:p><w:r><w:t>{i+1}. 【判断题】{stem}</w:t></w:r></w:p>\n"
                f"<w:p><w:r><w:t>学生答案：{student_ans}   正确答案：{correct_ans}</w:t></w:r></w:p>\n"
            )
        else:
            # single choice
            letters = [chr(ord('A')+j) for j in range(len(options))]
            correct_letter = correct[0] if correct else "A"
            if is_correct:
                student_letter = correct_letter
            else:
                wrongs = [l for l in letters if l != correct_letter]
                student_letter = random.choice(wrongs) if wrongs else correct_letter
            opts_text = "\n".join(
                f"<w:p><w:r><w:t>{chr(ord('A')+j)}、{opt}</w:t></w:r></w:p>"
                for j, opt in enumerate(options)
            )
            block = (
                f"<w:p><w:r><w:t>{i+1}. 【{type_cn}】{stem}</w:t></w:r></w:p>\n"
                f"{opts_text}\n"
                f"<w:p><w:r><w:t>学生答案：{student_letter}   正确答案：{correct_letter}</w:t></w:r></w:p>\n"
            )

        score = 2.0 if is_correct else 0.0
        total += score
        block += f"<w:p><w:r><w:t>题目得分：{score}</w:t></w:r></w:p>\n"
        q_blocks.append(block)

    submitted_at = f"2024-04-{random.randint(10,20):02d} {random.randint(8,22):02d}:{random.randint(0,59):02d}:00"
    content = "\n".join(q_blocks)
    xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:wordDocument xmlns:w="http://schemas.microsoft.com/office/word/2003/wordml">
<w:body>
<w:p><w:r><w:t>{TITLE}</w:t></w:r></w:p>
<w:p><w:r><w:t>答题人：{name}   学号：{sno}</w:t></w:r></w:p>
<w:p><w:r><w:t>提交时间：{submitted_at}</w:t></w:r></w:p>
<w:p><w:r><w:t>作业得分：{total}</w:t></w:r></w:p>
{content}
</w:body>
</w:wordDocument>"""
    return xml.encode("utf-8")


zip_path = DATA / "student_answers.zip"
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
    for student, profile in zip(STUDENTS, PROFILES):
        uid, name, sno, school, dept, major, cls, year = student
        filename = f"{school}-{major}-{cls}-{sno}-{name}.doc"
        doc_bytes = make_doc(student, profile)
        zf.writestr(filename, doc_bytes)

print(f"  ✅ {zip_path.name} ({len(STUDENTS)} fichiers .doc)")

print()
print("=" * 55)
print("Seed complet !")
print(f"  Questions : {len(QUESTIONS)} (15 KPs × 4)")
print(f"  Étudiants : {len(STUDENTS)} (2 classes)")
print(f"  KPs couverts : {[k for k,_ in KPS]}")
print()
print("Prochaines étapes dans WSL (backend/) :")
print("  1. cd $PROJECT/data-pipeline")
print("  2. python run_etl.py questions ../data/人工智能基础第1章单元测试.xlsx --course-code AI101 --course-name 人工智能基础")
print("  3. cd $PROJECT && cat backend/db/migrate_add_auth.sql | docker compose exec -T postgres psql -U postgres -d ai_precision_teaching")
print("  4. cd data-pipeline && python run_etl.py class-export ../data/class_export.xlsx --course-code AI101")
print("  5. python run_etl.py answers ../data/student_answers.zip --course-code AI101")
print("  6. python run_etl.py knowledge-graph ../data/knowledge_graph.xlsx")
