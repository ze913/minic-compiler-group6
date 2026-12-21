; ModuleID = '<string>'
source_filename = "<string>"
target triple = "unknown-unknown-unknown"

@fmt.write = internal constant [4 x i8] c"%d\0A\00"
@fmt.read = internal constant [3 x i8] c"%d\00"

define i32 @main() {
entry:
  %b.addr = alloca i32, align 4
  store i32 3, i32* %b.addr, align 4
  %.13 = call i32 (i8*, ...) @printf(i8* noundef nonnull dereferenceable(1) getelementptr inbounds ([4 x i8], [4 x i8]* @fmt.write, i64 0, i64 0), i32 10)
  br label %while.cond.3

while.cond.3:                                     ; preds = %while.body.4, %entry
  %a.addr.0 = phi i32 [ 10, %entry ], [ %.26, %while.body.4 ]
  %.21 = icmp sgt i32 %a.addr.0, 0
  br i1 %.21, label %while.body.4, label %while.exit.5

while.body.4:                                     ; preds = %while.cond.3
  %.26 = add i32 %a.addr.0, -1
  br label %while.cond.3

while.exit.5:                                     ; preds = %while.cond.3
  %.30 = call i32 (i8*, ...) @scanf(i8* getelementptr inbounds ([3 x i8], [3 x i8]* @fmt.read, i64 0, i64 0), i32* nonnull %b.addr)
  %.32 = load i32, i32* %b.addr, align 4
  %.33 = shl i32 %.32, 1
  %.34 = add i32 %a.addr.0, %.33
  %.36 = call i32 (i8*, ...) @printf(i8* noundef nonnull dereferenceable(1) getelementptr inbounds ([4 x i8], [4 x i8]* @fmt.write, i64 0, i64 0), i32 %.34)
  ret i32 0
}

declare i32 @printf(i8*, ...)

declare i32 @scanf(i8*, ...)
