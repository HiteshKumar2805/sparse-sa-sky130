# KLayout batch script: render a routed SKY130 GDS to PNG (metal layers only, fixed colours).
# usage: klayout -zz -r scripts/render_layout.py -rd gds=<in.gds> -rd out=<out.png> -rd px=<px per mm>
#        -rd bbox="x0 y0 x1 y1" (die box in um, from metrics.json design__die__bbox; the image is cropped to it)
#        [-rd layers=li1,met1,met2,met3,met4,met5]
import pya
px = int(px)
try:
    layers
except NameError:
    layers = "met1,met2,met3,met4,met5"
# sky130 drawing layers (GDS layer/datatype) and display colours
LAY = {"li1": (67, 20, 0x9b59b6), "met1": (68, 20, 0x2e86de), "met2": (69, 20, 0xe74c3c),
       "met3": (70, 20, 0x27ae60), "met4": (71, 20, 0xf39c12), "met5": (72, 20, 0x8e44ad)}
lv = pya.LayoutView()
lv.set_config("background-color", "#ffffff")
lv.set_config("grid-visible", "false")
lv.set_config("text-visible", "false")
ci = lv.load_layout(gds, False)
lv.clear_layers()
for name in layers.split(","):
    l, d, c = LAY[name]
    p = pya.LayerPropertiesNode()
    p.source = f"{l}/{d}@1"
    p.fill_color = c
    p.frame_color = c
    p.dither_pattern = 0      # solid
    p.transparent = False
    p.visible = True
    lv.insert_layer(lv.end_layers(), p)
lv.max_hier()
x0, y0, x1, y1 = [float(v) for v in bbox.split()]
lv.zoom_box(pya.DBox(x0, y0, x1, y1))
lv.save_image(out, int(px * (x1 - x0) / 1000), int(px * (y1 - y0) / 1000))
print("wrote", out)
