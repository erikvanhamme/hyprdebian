# Images

A wide image, scaled down to the width:

![A wide diagram](wide.png)

Text before a narrow image ![a narrow icon](narrow.png) and text after it, in the same paragraph.

A path with an escape: ![narrow](./%6Earrow.png)

A missing file: ![the missing picture](missing.png)

A file that is not a PNG: ![not a png](not-png.png)

A remote image: ![a remote logo](https://example.org/logo.png) is never fetched.

A remote image without a scheme: ![protocol relative](//example.org/logo.png)

An image without alt text: ![](missing.png)

- An image in a list:

  ![narrow in a list](narrow.png)

> ![narrow in a quote](narrow.png)

## A heading with ![an icon](narrow.png)

| Image | Note |
| --- | --- |
| ![narrow in a table](narrow.png) | not shown in a table |
