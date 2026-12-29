"""Windows OSS CAD Suite 14: use the Icarus front end and compiler directly.

Flags follow the IVERILOG_ICONFIG dump for -g2012 -s tb -o sim.
For these two self-contained .v files no library or VHDL lookup is needed.
"""
import shutil
from pathlib import Path
from time import perf_counter_ns

FLAGS = """generation:2012
generation:no-specify
generation:no-interconnect
generation:assertions
generation:xtypes
generation:io-range-error
generation:no-strict-ca-eval
generation:no-strict-expr-width
generation:shared-loop-index
generation:no-allow-real-arg-to-bits
generation:no-verilog-ams
generation:strict-net-var-declaration
generation:strict-parameter-declaration
generation:icarus-misc
warnings:nu
ignore_missing_modules:false
out:sim
iwidth:32
widthcap:65536
"""
MODULES = "system vhdl_sys vhdl_textio v2005_math va_math v2009".split()


def install(c):
    lib = Path(shutil.which("iverilog")).resolve().parents[1]/"lib"/"ivl"
    original = c.tool_run
    cfg = "root:tb\nbasedir:"+str(lib)+"\n"
    cfg += "".join("module:"+str(lib/(name+".vpi"))+"\n" for name in MODULES)+FLAGS
    pp = f"D:__ICARUS__=1\nI:{lib / 'include'}\nrelative include:false\n"
    c.COMPILE = ["ivlpp","-L","-Fpp.cfg","candidate.v","testbench.v",
                 ">", "combined.v","&&","ivl","-Ccompile.cfg","-C$IVL/vvp.conf","--","combined.v"]
    def tool(command,work):
        if command != c.COMPILE:
            return original(command,work)
        start = perf_counter_ns()
        (work/'compile.cfg').write_text(cfg,encoding='utf8')
        (work/'pp.cfg').write_text(pp,encoding='utf8')
        pre=original([str(lib/'ivlpp.exe'),*command[1:5]],work)
        if pre['returncode']!=0:
            raise RuntimeError(pre)
        (work/'combined.v').write_bytes(pre['stdout'].encode())
        main=original([str(lib/'ivl.exe'),'-Ccompile.cfg','-C'+str(lib/'vvp.conf'),
                       '--','combined.v'],work)
        if main['returncode'] is not None and main['returncode']>255:
            raise RuntimeError(main)
        return dict(command=command,returncode=main['returncode'],elapsed_ns=perf_counter_ns()-start,
                    stdout=main['stdout'],stderr=pre['stderr']+main['stderr'],
                    preprocessing_ns=pre['elapsed_ns'],preprocessing_code=pre['returncode'],
                    preprocessed_sha256=c.digest((work/'combined.v').read_bytes()))
    c.tool_run=tool
    return dict(flags=FLAGS,modules=MODULES,pp=pp.replace(str(lib),'$IVL'),
                sha256={f:c.digest((lib/f).read_bytes()) for f in
                        ['ivlpp.exe','ivl.exe','vvp.conf','vvp.tgt']})
