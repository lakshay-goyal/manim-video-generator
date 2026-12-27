---
description: Typst maths syntax (fractions, integrals, matrices, aligned steps) and how to animate equations
---
# Typst maths, for people who know LaTeX
| LaTeX | Typst |
|---|---|
| `\frac{a}{b}` | `a/b` or `frac(a, b)`; group with parentheses: `(a+b)/c` (they disappear) |
| `x^{10}`, `x_{ij}` | `x^10`, `x_(i j)` |
| `\sqrt{x}`, `\sqrt[3]{x}` | `sqrt(x)`, `root(3, x)` |
| `\int_a^b f(x)\,dx` | `integral_a^b f(x) dif x` |
| `\sum_{i=1}^{n}` | `sum_(i=1)^n` |
| `\lim_{x \to 0}` | `lim_(x -> 0)` |
| `\alpha \Delta \pi \theta` | `alpha Delta pi theta` |
| `\cdot \times \pm \infty` | `dot times plus.minus infinity` |
| `\le \ge \ne \approx \Rightarrow` | `<= >= != approx =>` |
| `\vec{v}`, `\hat{x}`, `\bar{x}` | `arrow(v)`, `hat(x)`, `overline(x)` |
| `\partial \nabla` | `partial nabla` |
| `\begin{pmatrix}a&b\\c&d\end{pmatrix}` | `mat(a, b; c, d)` |
| `\text{if}` | `"if"` |
| `\mathbb{R}` | `RR` |
| `\begin{cases}` | `cases(a "if" x > 0, b "otherwise")` |

- Adjacent letters form one name: write `a b` for a times b. `ab` is an error.
- Words must be quoted, including `"or"` and `"and"` (bare `or` prints a logic symbol).
- Several terms: `x_(i j)`, `e^(-x)`. Without the parentheses only the first symbol is raised or lowered.
- A dollar sign breaks the formula. Put money in a `label`.
- No backslash commands. Use plain Python strings, single-quoted when the source contains double quotes.

# Parts
`eq = formula("{{ m : mass }} {{ c^2 : c2 }} = E")`, then `eq.select("mass").set_color(ACCENT)`. Put spaces inside the braces and around the colon. `select` only knows the names you defined; any other name is an error.

```python
formula("\\frac{a}{b} \\cdot mc^2")        # wrong: LaTeX commands, and mc is one unknown name
formula("frac(a, b) dot m c^2")            # right
formula('{{ "speed" : v }} = {{ "distance" : d }} / {{ "time" : t }}')   # right: words quoted, parts named
```

# Animating equations
- Write a first equation with `Write(eq)`.
- To derive, keep the previous line and play `TransformFromCopy(old, new)`, then `old.animate.fade(0.5)`.
- To morph in place, use `TransformMatchingShapes(old, new)`.
- To cancel terms, use `Create(Line(...))` across them, then fade them.
- Give the reason for each step beside it with `label(reason, SMALL, MUTED)`.
- Show the matching picture too (area, number line, graph), not only symbols.
