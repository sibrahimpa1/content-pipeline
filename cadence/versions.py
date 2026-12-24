"""Word-level differences between two versions of a post."""
import re


def diff(a, b):
    """[[op, text]]: "=" kept, "-" removed, "+" added. Longest common subsequence over words and spaces."""
    A, B = re.findall(r"\s+|\S+", a), re.findall(r"\s+|\S+", b)
    L = [[0] * (len(B) + 1) for _ in range(len(A) + 1)]
    for i in range(len(A) - 1, -1, -1):
        for j in range(len(B) - 1, -1, -1):
            L[i][j] = L[i + 1][j + 1] + 1 if A[i] == B[j] else max(L[i + 1][j], L[i][j + 1])
    out, i, j = [], 0, 0

    def put(op, w):
        if out and out[-1][0] == op:
            out[-1][1] += w
        else:
            out.append([op, w])
    while i < len(A) or j < len(B):
        if i < len(A) and j < len(B) and A[i] == B[j]:
            put("=", A[i]); i += 1; j += 1
        elif j == len(B) or (i < len(A) and L[i + 1][j] >= L[i][j + 1]):
            put("-", A[i]); i += 1
        else:
            put("+", B[j]); j += 1
    return out
