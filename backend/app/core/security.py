import bcrypt

def hash_password(plain_password: str) -> str:
    """
    把明文密码变成可入库的哈希。

    bcrypt 自带盐，同样明文每次哈希结果不同，但都能被 verify 校验。
    返回 str，方便直接写入 User.password_hash。
    """

    hashed = bcrypt.hashpw(
        plain_password.encode("utf-8"),
        bcrypt.gensalt(),
    )

    return hashed.decode("utf-8")

def verify_password(plain_password: str, password_hash: str) -> bool:
    """
    校验明文是否匹配已存哈希。

    登录时只用这个函数，不要自己拆哈希或比对字符串。
    """

    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        password_hash.encode("utf-8"),
    )