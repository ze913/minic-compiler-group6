int n;
int s = 0;
read(n);
while (n > 0) {
    s = s + n;
    n = n - 1;
}
if (s > 0) {
    write(s);
} else {
    write(0);
}
