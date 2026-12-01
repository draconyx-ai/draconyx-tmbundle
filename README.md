# Draconyx grammar

The TextMate grammar of [Draconyx](https://draconyx.ai), scope `source.draconyx`, for `.ax` files. GitHub highlights Draconyx with it through [Linguist](https://github.com/github-linguist/linguist).

`test/check.sh` compiles every regular expression, compares the fixture of the hard constructs with its snapshot, and tokenizes a program, failing on an open scope or an `invalid` token. It needs only python3.

MIT licence, see LICENSE.
