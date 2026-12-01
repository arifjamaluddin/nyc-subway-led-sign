"""Stand-in for the LED library so the sign can render to an image here."""
class _Glyph:
    def __init__(s, w, h, xo, yo, dw, rows): s.w,s.h,s.xo,s.yo,s.dw,s.rows=w,h,xo,yo,dw,rows
class _Font:
    def LoadFont(self, path):
        self.g={}; lines=open(path).read().split("\n"); i=0
        while i<len(lines):
            if lines[i].startswith("STARTCHAR"):
                enc=dw=None; bbx=None; rows=[]
                while not lines[i].startswith("ENDCHAR"):
                    l=lines[i]
                    if l.startswith("ENCODING"): enc=int(l.split()[1])
                    elif l.startswith("DWIDTH"): dw=int(l.split()[1])
                    elif l.startswith("BBX"): bbx=list(map(int,l.split()[1:]))
                    elif l=="BITMAP":
                        i+=1
                        while not lines[i].startswith("ENDCHAR"): rows.append(int(lines[i],16)); i+=1
                        continue
                    i+=1
                w,h,xo,yo=bbx; self.g[enc]=_Glyph(w,h,xo,yo,dw,rows)
            i+=1
    def CharacterWidth(self, c): return self.g[c].dw if c in self.g else 0
class _Color:
    def __init__(s,r,g,b): s.red,s.green,s.blue=r,g,b
class graphics:
    Font=_Font; Color=_Color
    @staticmethod
    def DrawText(canvas, font, x, y, color, text):
        for ch in text:
            g=font.g.get(ord(ch))
            if not g: continue
            top=y-g.h-g.yo
            nbytes=(g.w+7)//8
            for r,bits in enumerate(g.rows):
                for cx in range(g.w):
                    if bits & (1 << (nbytes*8-1-cx)): canvas.SetPixel(x+cx, top+r, color.red,color.green,color.blue)
            x+=g.dw
        return x
class RGBMatrix: pass
class RGBMatrixOptions: pass
