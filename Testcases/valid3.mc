// scopes and shadowing
int x = 1;
{
    int x = 2;      // shadows the outer x
    print(x);
}
print(x);
int n;
read(n);
bool even = n % 2 == 0;
if (even) print(n); else print(0);
