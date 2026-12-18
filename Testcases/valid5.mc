// factorial: loop, algebraic identities, constant condition, unused variable
int n;
read(n);
int fact = 1;
int i = 1;
int unused = 99;
while (i <= n) {
    fact = fact * i + 0;
    i = i + 1;
}
int zero = n * 0;
if (n > 0 && true) {
    print(fact);
} else {
    print(zero);
}
