# 2:4 sparse systolic array and its dense baseline - simulation and synthesis helpers
# Needs: python3 + numpy, iverilog (sim), yosys (synth). Run inside the OpenLane nix-shell.

R    ?= 4
N    ?= 4
M    ?= 64
ZS   ?= 1
CG   ?= 1
SEED ?= 1
BUILD := build
RTL   := rtl/cg_cells.v rtl/sparse_pe.v rtl/sparse_array.v rtl/sparse_sa_top.v
RTL_D := rtl/cg_cells.v rtl_dense/dense_pe.v rtl_dense/dense_array.v rtl_dense/dense_sa_top.v

.PHONY: all model sim sim-both sim-dense sim-dense-both sim-all \
        synth-generic synth-ecp5 synth-dense-generic synth-dense-ecp5 accuracy sim-pp synth-pp-generic sim-npu sim-chip sim-chip-gl infer paper newpaper docx docx-flow clean

all: sim-all

# golden model + dataflow check + hex vectors (no Verilog tools needed)
model:
	python3 model/gen_vectors.py --R $(R) --N $(N) --M $(M) --seed $(SEED) --out $(BUILD)

sim: model
	iverilog -g2012 -s tb_sparse_sa \
	  -P tb_sparse_sa.R=$(R) -P tb_sparse_sa.N=$(N) -P tb_sparse_sa.M=$(M) -P tb_sparse_sa.ZS=$(ZS) -P tb_sparse_sa.CG=$(CG) \
	  -o $(BUILD)/sim.vvp $(RTL) tb/tb_sparse_sa.v
	cd $(BUILD) && vvp sim.vvp

# all four ZERO_SKIP x CLOCK_GATE variants; every one must PASS with identical outputs
sim-both:
	$(MAKE) sim ZS=0 CG=0
	$(MAKE) sim ZS=0 CG=1
	$(MAKE) sim ZS=1 CG=0
	$(MAKE) sim ZS=1 CG=1

# dense baseline: same weights (pruned, stored densely), same expected outputs
# WG=1: dense multipliers with a zero stationary weight get a zero activation operand (weight gating)
WG   ?= 0
sim-dense: model
	iverilog -g2012 -s tb_dense_sa -DSA_WEIGHT_GATE=$(WG) \
	  -P tb_dense_sa.R=$(R) -P tb_dense_sa.N=$(N) -P tb_dense_sa.M=$(M) -P tb_dense_sa.ZS=$(ZS) -P tb_dense_sa.CG=$(CG) \
	  -o $(BUILD)/sim_dense.vvp $(RTL_D) tb/tb_dense_sa.v
	cd $(BUILD) && vvp sim_dense.vvp

sim-dense-both:
	$(MAKE) sim-dense ZS=0 CG=0
	$(MAKE) sim-dense ZS=0 CG=1
	$(MAKE) sim-dense ZS=1 CG=0
	$(MAKE) sim-dense ZS=1 CG=1

sim-all: sim-both sim-dense-both

# technology-independent gate count
synth-generic:
	mkdir -p $(BUILD)
	yosys -q -l $(BUILD)/synth_generic.log -p "read_verilog -sv $(RTL); \
	  chparam -set R $(R) -set N $(N) -set ZERO_SKIP $(ZS) -set CLOCK_GATE $(CG) sparse_sa_top; \
	  synth -top sparse_sa_top -flatten; stat"
	@tail -n 40 $(BUILD)/synth_generic.log

# FPGA resource mapping for a Lattice ECP5 (open flow)
synth-ecp5:
	mkdir -p $(BUILD)
	yosys -q -l $(BUILD)/synth_ecp5.log -p "read_verilog -sv $(RTL); \
	  chparam -set R $(R) -set N $(N) -set ZERO_SKIP $(ZS) -set CLOCK_GATE $(CG) sparse_sa_top; \
	  synth_ecp5 -top sparse_sa_top -json $(BUILD)/sparse_sa_ecp5.json; stat"
	@tail -n 40 $(BUILD)/synth_ecp5.log

synth-dense-generic:
	mkdir -p $(BUILD)
	yosys -q -l $(BUILD)/synth_dense_generic.log -p "read_verilog -sv $(RTL_D); \
	  chparam -set R $(R) -set N $(N) -set ZERO_SKIP $(ZS) -set CLOCK_GATE $(CG) dense_sa_top; \
	  synth -top dense_sa_top -flatten; stat"
	@tail -n 40 $(BUILD)/synth_dense_generic.log

synth-dense-ecp5:
	mkdir -p $(BUILD)
	yosys -q -l $(BUILD)/synth_dense_ecp5.log -p "read_verilog -sv $(RTL_D); \
	  chparam -set R $(R) -set N $(N) -set ZERO_SKIP $(ZS) -set CLOCK_GATE $(CG) dense_sa_top; \
	  synth_ecp5 -top dense_sa_top -json $(BUILD)/dense_sa_ecp5.json; stat"
	@tail -n 40 $(BUILD)/synth_dense_ecp5.log

# accuracy of the 2:4 INT8 network on the digits dataset, checked through the array model
# needs numpy and scikit-learn
accuracy:
	python3 model/accuracy_experiment.py --seeds 10 --out results/accuracy

# whole digits MLP on the NPU RTL (needs numpy + scikit-learn and results/accuracy)
infer:
	python3 model/infer_chip.py --out results/inference

# paper: figures/tables/numbers from results/, then the PDF
# IEEE conference format needs IEEEtran.cls: taken from nix's TeX Live when it is not installed
# (without it the paper falls back to a plain two-column article)
TEXSHELL := $(if $(shell kpsewhich IEEEtran.cls 2>/dev/null),sh -c,nix-shell -p "texlive.combine { inherit (texlive) scheme-medium ieeetran; }" --run)
# make paper BLIND=1: anonymous author block and repository URL (blind review)
PAPERSRC := $(if $(BLIND),\def\blindreview{1}\input{main},main.tex)
paper:
	python3 scripts/paper_assets.py
	cd paper && $(TEXSHELL) "pdflatex -interaction=nonstopmode -jobname=main '$(PAPERSRC)' > /dev/null && pdflatex -interaction=nonstopmode -jobname=main '$(PAPERSRC)' | tail -1"

# Word version of the paper in the IEEE layout (pandoc from the LaTeX source, then restyled:
# two columns, Times, IEEE margins; figures as 300-dpi PNG)
# Word version with the PDF's exact layout (every line, column, page and float where main.pdf has it)
docx: paper
	nix-shell -p "python3.withPackages (p: [p.pymupdf p.python-docx p.pillow])" --run "python3 scripts/paper_docx_exact.py paper/main.pdf paper/main.docx build/docx_exact"

# reflowing Word version (pandoc from main.tex, IEEE-like styles; text reflows when edited)
docx-flow: paper
	python3 scripts/paper_docx.py
	for f in arch pe layout power; do nix-shell -p poppler-utils --run "pdftoppm -r 300 -png -singlefile paper/figs/$$f.pdf build/docx/figs/$$f"; done
	cd build/docx && nix-shell -p pandoc --run "pandoc main_docx.tex -f latex -t docx -o plain.docx"
	nix-shell -p "python3.withPackages (p: [p.python-docx])" --run "python3 scripts/paper_docx_ieee.py build/docx/plain.docx build/docx/main_flow.docx"

# single-design paper (paper/newpaper.tex): same numbers and tables, plus the chip block diagram
newpaper:
	python3 scripts/paper_assets.py
	python3 scripts/newpaper_figs.py
	cd paper && $(TEXSHELL) "pdflatex -interaction=nonstopmode newpaper.tex > /dev/null && pdflatex -interaction=nonstopmode newpaper.tex | tail -1"

# post-processing stage (bias, requant, ReLU/saturate): vectors from the real quantized network + random
# needs numpy; scikit-learn optional (falls back to random-only beats)
sim-pp:
	python3 model/gen_postproc_vectors.py --out $(BUILD)/pp
	iverilog -g2012 -s tb_postproc -P tb_postproc.B=$$(wc -l < $(BUILD)/pp/in.hex) \
	  -o $(BUILD)/sim_pp.vvp rtl/postproc.v tb/tb_postproc.v
	cd $(BUILD) && vvp sim_pp.vvp

synth-pp-generic:
	mkdir -p $(BUILD)
	yosys -q -l $(BUILD)/synth_pp_generic.log -p "read_verilog -sv rtl/postproc.v; \
	  synth -top postproc -flatten; stat"
	@tail -n 40 $(BUILD)/synth_pp_generic.log

# whole core through the host bus (array + postproc + buffers + controller)
sim-npu: model
	iverilog -g2012 -s tb_npu_top -o $(BUILD)/sim_npu.vvp $(RTL) rtl/postproc.v rtl/npu_top.v tb/tb_npu_top.v
	cd $(BUILD) && vvp sim_npu.vvp

# whole chip through the SPI pins
sim-chip: model
	iverilog -g2012 -s tb_chip_top -o $(BUILD)/sim_chip.vvp $(RTL) rtl/postproc.v rtl/npu_top.v \
	  rtl/spi_slave.v rtl/chip_top.v tb/tb_chip_top.v
	cd $(BUILD) && vvp sim_chip.vvp

# whole chip at gate level: final netlist of the 'chip_e' OpenLane run (signed-off chip),
# SPI-pin test; the netlist's buffers are 16 beats, so M=16. Takes ~5 min.
PDKV ?= $(shell find $${PDK_ROOT:-$$HOME/.volare} -path '*sky130A/libs.ref/sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v' 2>/dev/null | head -1)
sim-chip-gl: model
	iverilog -g2012 -DGL -DFUNCTIONAL -DUNIT_DELAY='#0' -s tb_chip_top -P tb_chip_top.M=16 \
	  -o $(BUILD)/gl_chip.vvp $(dir $(PDKV))primitives.v $(PDKV) openlane/runs/chip_e/final/nl/chip_top.nl.v tb/tb_chip_top.v
	cd $(BUILD) && vvp -n gl_chip.vvp

clean:
	rm -rf $(BUILD)
