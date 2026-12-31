## Summary

- What changed and why?

## Verification

- [ ] `/usr/bin/python3 -m compileall -q src tests scripts/compile-po.py`
- [ ] `/usr/bin/python3 scripts/compile-po.py`
- [ ] `PYTHONPATH=src /usr/bin/python3 -W error::ResourceWarning -m unittest discover -s tests -v`
- [ ] `./scripts/build-deb.sh` succeeds and `dpkg-deb --info` is valid
- [ ] No new root prompts on startup and no weakened helper allowlists
