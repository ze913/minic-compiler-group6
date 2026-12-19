# mini-C 文法（上下文无关文法 CFG）
# 依据：编译原理-期末项目(2026) PDF 附录，共 37 条产生式
#
# 文件格式约定：
#   1. 每行一条产生式：  左部 -> 右部候选1 | 右部候选2 | ...
#   2. 候选式内部的符号用空白分隔（一个符号就是一整个 Token，如 == 是一个符号）
#   3. 空产生式（ε）统一写成 eps
#   4. 以 # 开头的行是注释，空行忽略
#   5. 出现在任一条产生式左部的符号 = 非终结符；只在右部出现的 = 终结符
#   6. 开始符号约定为第一条产生式的左部（即 S）
#
# 注意事项（PDF 备注）：
#   - IDENT / NUMBER 是词法层产出的 Token，语法层视为终结符
#   - 关系表达式不支持连续比较（不允许 a < b < c）
#   - else 与最近的、尚未匹配 else 的 if 配对

# ---- 程序整体结构与语句序列 (1)-(4) ----
S              -> Program
Program        -> StatementList
StatementList  -> Statement StatementList | eps

# ---- 语句种类分类 (5)-(11) ----
Statement      -> VarDecl | AssignStmt | IfStmt | WhileStmt | ReadStmt | WriteStmt | CompoundStmt

# ---- 具体语句定义 (12)-(20) ----
# 变量声明：int x; 或 int x = 5;（仅支持 int）
VarDecl        -> int IDENT ; | int IDENT = Expr ;
# 赋值语句：x = Expr;
AssignStmt     -> IDENT = Expr ;
# 复合语句（代码块）：{ StatementList }
CompoundStmt   -> { StatementList }
# 条件分支：if (Expr) Stmt 或 if (Expr) Stmt else Stmt
IfStmt         -> if ( Expr ) Statement | if ( Expr ) Statement else Statement
# 循环：while (Expr) Stmt
WhileStmt      -> while ( Expr ) Statement
# 输入输出
ReadStmt       -> read ( IDENT ) ;
WriteStmt      -> write ( Expr ) ;

# ---- 表达式与运算符优先级 (21)-(37) ----
# 表达式入口：关系表达式（优先级最低）
Expr           -> RelExpr
# 关系表达式：AddExpr 比较 AddExpr，或者直接就是 AddExpr（不比较）
# 注意：左右都是 AddExpr，因此天然不支持 a < b < c 连比
RelExpr        -> AddExpr < AddExpr | AddExpr > AddExpr | AddExpr == AddExpr
                | AddExpr != AddExpr | AddExpr <= AddExpr | AddExpr >= AddExpr
                | AddExpr
# 加减算术表达式（左结合，优先级中）——含直接左递归，建表前需消除
AddExpr        -> AddExpr + Term | AddExpr - Term | Term
# 乘除算术表达式（左结合，优先级高）——含直接左递归，建表前需消除
Term           -> Term * Factor | Term / Factor | Factor
# 基本因子：变量、整型常数、括号表达式
Factor         -> IDENT | NUMBER | ( Expr )
