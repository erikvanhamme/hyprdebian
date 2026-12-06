A fenced code block, with blank lines in it:

```sh
#!/usr/bin/env bash
set -euo pipefail


for f in *.md; do
	hd-mdview "$f"
done
```

An indented code block:

    int main()
    {
        return 0;
    }

Tabs expand to stops of 4 columns:

```
a	b	c
ab	abc	abcd	e
	x
		y
```

A long line goes on behind a mark:

```
echo "this line is a good deal longer than the width of the text, so it goes on"
short
```

Wide characters in code:

```
日本語のテキストは一文字が二つの列を取ります
emoji 🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂 end
```

- Code in a list:

  ```
  make test
  make -C packages/hd-base deb with a long line
  ```

> Code in a quote:
>
>     x = 1
