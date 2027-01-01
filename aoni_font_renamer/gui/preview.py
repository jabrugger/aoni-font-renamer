"""Read-only presentation of engine output; filters never alter processing."""
import ast
import csv
import json
import re
from pathlib import Path
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPixmap, QPainter, QPen
from PySide6.QtCore import Qt, QAbstractTableModel, QSortFilterProxyModel, QModelIndex, QUrl
from PySide6.QtWidgets import (QApplication, QFileDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QComboBox, QMenu, QPushButton, QTableView, QPlainTextEdit, QSplitter, QHeaderView)

TEXT = {
 'es': {'discard':'Mover a DESCARTADOS', 'rename':'Renombrar', 'internal':'Limpiar nombre interno', 'duplicate':'Eliminar duplicado',
        'extract':'Extraer colección', 'error':'Error', 'warning':'Advertencia', 'all':'Todas las acciones',
        'all_status':'Todos los estados',
        'search':'Buscar por nombre o carpeta…', 'headers':['Estado','Acción','Nombre actual','Nombre propuesto'],
        'folder':'Carpeta', 'detail':'Seleccioná un archivo para ver sus detalles.', 'keep':'Conservar',
        'empty_clean':'Sin cambios pendientes: la carpeta ya está ordenada.',
        'open_folder':'Abrir carpeta', 'copy_path':'Copiar ruta',
        'open_bak':'Abrir carpeta BAK', 'open_discarded':'Abrir carpeta DESCARTADOS',
        'export':'Exportar…', 'export_title':'Exportar resultados', 'export_filter':'CSV (*.csv);;JSON (*.json)',
        'hint':'Los filtros solo cambian la vista. Se aplicará el resultado completo de la vista previa.',
        'summary':'Archivos: {files} · Renombrados: {rename} · Cambios internos: {internal} · Duplicados: {duplicate} · Descartados: {discard} · Errores: {error} · Advertencias: {warning}',
        'stale':'Configuración modificada: generá una nueva vista previa antes de aplicar.'},
 'en': {'discard':'Move to DESCARTADOS', 'rename':'Rename', 'internal':'Clean internal name', 'duplicate':'Remove duplicate',
        'extract':'Extract collection', 'error':'Error', 'warning':'Warning', 'all':'All actions',
        'all_status':'All statuses',
        'search':'Search by name or folder…', 'headers':['Status','Action','Current name','Proposed name'],
        'folder':'Folder', 'detail':'Select a file to inspect its details.', 'keep':'Keep',
        'empty_clean':'No changes needed: this folder is already in order.',
        'open_folder':'Open folder', 'copy_path':'Copy path',
        'open_bak':'Open BAK folder', 'open_discarded':'Open DESCARTADOS folder',
        'export':'Export…', 'export_title':'Export results', 'export_filter':'CSV (*.csv);;JSON (*.json)',
        'hint':'Filters only change the view. Applying processes the complete preview result.',
        'summary':'{files} files · {rename} renamed · {internal} internal edits · {duplicate} duplicates · {discard} discarded · {error} errors · {warning} warnings',
        'stale':'Configuration changed: generate a new preview before applying.'}
}


def unquote(value):
    try:
        result=ast.literal_eval(value)
        return result if isinstance(result,str) else value
    except (ValueError,SyntaxError):
        return value


class PreviewModel(QAbstractTableModel):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner=owner
        self.icons={}
        for status,color in [('done','#7dd99b'),('error','#ef8d88')]:
            pixmap=QPixmap(18,18); pixmap.fill(Qt.GlobalColor.transparent)
            painter=QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(color),2.4))
            if status=='done':
                painter.drawLine(3,9,7,13); painter.drawLine(7,13,15,4)
            else:
                painter.drawLine(4,4,14,14); painter.drawLine(14,4,4,14)
            painter.end(); self.icons[status]=QIcon(pixmap)
    def rowCount(self,parent=None): return len(self.owner.rows)
    def columnCount(self,parent=None): return 4
    def headerData(self,section,orientation,role=Qt.ItemDataRole.DisplayRole):
        if orientation==Qt.Orientation.Horizontal and role==Qt.ItemDataRole.DisplayRole:
            return TEXT[self.owner.language]['headers'][section]
    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid(): return None
        row=self.owner.rows[index.row()]
        if role==Qt.ItemDataRole.DecorationRole and index.column()==0:
            return self.icons.get(row.get('status'))
        if role==Qt.ItemDataRole.ForegroundRole and index.column()==0:
            return QColor({'done':'#7dd99b','error':'#ef8d88','processing':'#e2b97b'}.get(row.get('status'),'#a2acba'))
        if role==Qt.ItemDataRole.ToolTipRole: return row['folder']
        if role==Qt.ItemDataRole.DisplayRole:
            return [self.owner.status_text(row),', '.join(TEXT[self.owner.language][a] for a in row['actions']),row['current'],row['new']][index.column()]


class PreviewFilter(QSortFilterProxyModel):
    def filterAcceptsRow(self,index,parent):
        owner=self.sourceModel().owner
        row=owner.rows[index]
        action=owner.action.currentData()
        status=owner.status_filter.currentData()
        query=owner.search.text().casefold().strip()
        return ((not action or action in row['actions'])
                and (not status or row.get('status', 'preview') == status)
                and (not query or query in (' '.join([row['current'],row['new'],row['folder']])).casefold()))


class PreviewWidget(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.language='es'; self.rows=[]; self.lookup={}; self.block=[]; self.applying=False; self.has_completed_run=False; self.structured_mode=False
        layout=QVBoxLayout(self)
        self.summary=QLabel(); self.summary.setWordWrap(True); layout.addWidget(self.summary)
        controls=QHBoxLayout(); self.search=QLineEdit(); self.action=QComboBox(); self.status_filter=QComboBox(); self.export_button=QPushButton()
        controls.addWidget(self.search,1); controls.addWidget(self.action); controls.addWidget(self.status_filter); controls.addWidget(self.export_button); layout.addLayout(controls)
        self.model=PreviewModel(self); self.proxy=PreviewFilter(self); self.proxy.setSourceModel(self.model)
        self.table=QTableView(); self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True); self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().resizeSection(0,140)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().resizeSection(1,260)
        self.table.sortByColumn(2,Qt.SortOrder.AscendingOrder)
        self.table.verticalHeader().hide()
        self.details=QPlainTextEdit(); self.details.setReadOnly(True); self.details.setMaximumBlockCount(160); self.details.setMinimumHeight(200)
        self.detail_caption=QLabel()
        self.detail_caption.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_caption.setObjectName('detailCaption')
        self.detail_caption.setWordWrap(True)
        detail_panel=QWidget()
        detail_layout=QVBoxLayout(detail_panel)
        detail_layout.setContentsMargins(0,0,0,0)
        detail_layout.addWidget(self.detail_caption)
        detail_layout.addWidget(self.details,1)
        self.splitter=QSplitter(Qt.Orientation.Vertical)
        self.splitter.setHandleWidth(10)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.table)
        self.splitter.addWidget(detail_panel)
        self.splitter.setSizes([270,290])
        layout.addWidget(self.splitter,1)
        self.hint=QLabel(); self.hint.setWordWrap(True); layout.addWidget(self.hint)
        self.search.textChanged.connect(self.filter_changed)
        self.action.currentIndexChanged.connect(self.filter_changed)
        self.status_filter.currentIndexChanged.connect(self.filter_changed)
        self.export_button.clicked.connect(self._export_results)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.selectionModel().selectionChanged.connect(lambda *args:self.show_detail(self.selected_index()))
        self.set_language('es')

    def set_language(self,language):
        self.language=language; text=TEXT[language]; selected=self.action.currentData()
        self.action.blockSignals(True); self.action.clear(); self.action.addItem(text['all'],'')
        for key in ['rename','internal','duplicate','extract','discard','error','warning']: self.action.addItem(text[key],key)
        self.action.setCurrentIndex(max(0,self.action.findData(selected))); self.action.blockSignals(False)
        selected_status=self.status_filter.currentData()
        self.status_filter.blockSignals(True); self.status_filter.clear(); self.status_filter.addItem(text['all_status'],'')
        for key in ['preview','pending','processing','done','error','warning','unchanged','not_processed']:
            self.status_filter.addItem(self.status_text({'status':key}),key)
        self.status_filter.setCurrentIndex(max(0,self.status_filter.findData(selected_status))); self.status_filter.blockSignals(False)
        self.search.setPlaceholderText(text['search']); self.details.setPlaceholderText(text['detail'])
        self.export_button.setText(text['export'])
        self.splitter.handle(1).setToolTip('Arrastrá para ajustar la altura de la lista y los detalles.' if language=='es' else 'Drag to resize the list and details.')
        self.hint.setText(text['hint']); self.refresh(); self.show_detail(self.selected_index())

    def reset(self):
        self.rows=[]; self.lookup={}; self.block=[]; self.applying=False; self.has_completed_run=False; self.structured_mode=False; self.details.clear(); self.refresh()

    def stale(self): self.hint.setText(TEXT[self.language]['stale'])

    def selected_index(self):
        selected=self.table.selectionModel().selectedRows()
        return selected[0] if selected else QModelIndex()

    def select_visible(self,source_row=None):
        index=self.proxy.mapFromSource(self.model.index(source_row,0)) if source_row is not None else QModelIndex()
        if not index.isValid() and self.proxy.rowCount(): index=self.proxy.index(0,0)
        if index.isValid():
            self.table.setCurrentIndex(index)
            self.table.selectRow(index.row())
        else:
            self.table.clearSelection()
        self.show_detail(self.selected_index())

    def filter_changed(self,*args):
        source=self.proxy.mapToSource(self.selected_index())
        preferred=source.row() if source.isValid() else None
        self.proxy.invalidate()
        self.select_visible(preferred)
        self.export_button.setEnabled(self.proxy.rowCount() > 0)

    def refresh(self):
        source=self.proxy.mapToSource(self.selected_index())
        preferred=source.row() if source.isValid() and source.row()<len(self.rows) else None
        self.model.beginResetModel(); self.model.endResetModel()
        self.select_visible(preferred)
        self.export_button.setEnabled(self.proxy.rowCount() > 0)
        counts={key:sum(key in r['actions'] for r in self.rows) for key in ['rename','internal','duplicate','discard','error','warning']}
        self.summary.setText(TEXT[self.language]['summary'].format(files=len(self.rows),**counts))
        self.export_button.setEnabled(self.proxy.rowCount() > 0)

    def consume(self,text):
        for line in text.splitlines():
            if line.startswith('GUI_EVENT: '):
                self.flush()
                try: self.apply_event(json.loads(line[11:]))
                except (ValueError,KeyError): pass
                continue
            if self.structured_mode:
                continue
            header=line in ('RENAME:','INTERNAL:','DUPLICATE:','EXTRACT:','DISCARD:') or line.startswith(('ERROR (','WARNING ('))
            boundary=bool(re.match(r'\d+ changes,|\d+ fonts with internal|=== |EXIT STATUS:|PREVIEW:|APPLY$|LOG:|PHASE:',line))
            if header or boundary: self.flush()
            if header: self.block=[line]
            elif self.block and not boundary: self.block.append(line)
        self.refresh()

    def finish(self): self.has_completed_run=True; self.flush(); self.refresh()

    def _record_operation(self, action, folder, current, new, detail):
        key=(folder.casefold(),current.casefold())
        index=self.lookup.get(key)
        if index is None:
            index=len(self.rows); self.rows.append({'actions':[],'current':current,'new':new,'folder':folder,'blocks':[],'status':'pending' if self.applying else 'preview','results':{}})
        row=self.rows[index]
        if action not in row['actions']: row['actions'].append(action)
        if action=='error': row['status']='error'
        elif action=='warning' and row['status']=='preview': row['status']='warning'
        if action in {'rename', 'discard'}: row['new']=new
        if action=='extract':
            targets=row.setdefault('extracted',[])
            if new not in targets: targets.append(new)
            row['new']='; '.join(targets)
        # Applying reports each previewed operation again.
        if detail[:12000] not in row['blocks']: row['blocks'].append(detail[:12000])
        self.lookup[key]=index
        if new and action!='extract': self.lookup[(folder.casefold(),new.casefold())]=index

    def apply_operation(self, event):
        self.block = []
        self._record_operation(
            event['action'],
            event.get('folder', ''),
            event.get('current', ''),
            event.get('new', ''),
            event.get('detail', ''),
        )

    def flush(self):
        if not self.block: return
        lines=self.block; self.block=[]; header=lines[0]
        fields={}
        for line in lines[1:]:
            if line.startswith('  ') and not line.startswith('    ') and ': ' in line:
                k,v=line.strip().split(': ',1); fields.setdefault(k,v)
        action={'RENAME:':'rename','INTERNAL:':'internal','DUPLICATE:':'duplicate','EXTRACT:':'extract','DISCARD:':'discard'}.get(header)
        if not action: action='error' if header.startswith('ERROR') else 'warning'
        folder=fields.get('FOLDER',''); current=unquote(fields.get('CURRENT',fields.get('FILE',fields.get('COLLECTION',''))))
        if action in ('error','warning'):
            path=fields.get('FILE','')
            if not path and '): ' in header: path=header.split('): ',1)[1].split(': ',1)[0]
            if path: current=Path(path).name; folder=str(Path(path).parent)
            else: current=header
        new=unquote(fields.get('NEW',current))
        if action=='duplicate': new=''; fields['KEEP']=fields.get('KEEP','')
        self._record_operation(action, folder, current, new, '\n'.join(lines))

    def status_text(self,row):
        status=row.get('status','preview')
        labels={'es':{'preview':'Por aplicar','pending':'Pendiente','processing':'Procesando','done':'Completado','error':'Error','warning':'Advertencia','unchanged':'Sin cambios','not_processed':'No procesado'},
                'en':{'preview':'Proposed','pending':'Pending','processing':'Processing','done':'Completed','error':'Error','warning':'Warning','unchanged':'Unchanged','not_processed':'Not processed'}}
        return labels[self.language].get(status,status)

    def begin_apply(self):
        self.applying=True
        for row in self.rows:
            row['results']={}
            row['status']='pending' if any(a in row['actions'] for a in ['rename','duplicate','extract','internal','discard']) else row.get('status','warning')
        self.refresh()

    def apply_event(self,event):
        # The first progress event precedes any operation text, so nothing is recorded twice.
        self.structured_mode = True
        event_type = event.get('type')
        if event_type == 'op':
            self.apply_operation(event)
            return
        if event_type in ('progress', 'summary') or 'path' not in event:
            return
        path=Path(event['path']); key=(str(path.parent).casefold(),path.name.casefold())
        index=self.lookup.get(key)
        if index is None: return
        row=self.rows[index]
        expected={'internal' if a=='internal' else 'file' for a in row['actions'] if a in ['rename','duplicate','extract','internal','discard']}
        phase,status=event['phase'],event['status']
        if phase not in expected: return
        if status=='processing':
            if row['status']!='error': row['status']='processing'
        else:
            if row['results'].get(phase)=='error': status='error'
            row['results'][phase]=status
            if 'error' in row['results'].values(): row['status']='error'
            elif 'not_processed' in row['results'].values(): row['status']='not_processed'
            elif expected.issubset(row['results']): row['status']='done' if 'done' in row['results'].values() else 'unchanged'
            else: row['status']='pending'

    def finish_apply(self):
        self.finish()
        for row in self.rows:
            if row['status'] in ('processing','pending'): row['status']='not_processed'
        self.refresh()

    def visible_rows(self):
        rows = []
        for proxy_row in range(self.proxy.rowCount()):
            source = self.proxy.mapToSource(self.proxy.index(proxy_row, 0))
            if source.isValid() and 0 <= source.row() < len(self.rows):
                rows.append(self.rows[source.row()])
        return rows

    def export_csv(self, path):
        with Path(path).open('w', encoding='utf-8-sig', newline='') as output:
            writer = csv.writer(output)
            writer.writerow(['status', 'actions', 'current', 'new', 'folder', 'details'])
            for row in self.visible_rows():
                writer.writerow([
                    self.status_text(row),
                    ', '.join(TEXT[self.language][a] for a in row['actions']),
                    row['current'],
                    row['new'],
                    row['folder'],
                    '\n\n'.join(row['blocks']),
                ])

    def export_json(self, path):
        payload = []
        for row in self.visible_rows():
            payload.append({
                'status': row.get('status', 'preview'),
                'status_label': self.status_text(row),
                'actions': list(row['actions']),
                'current': row['current'],
                'new': row['new'],
                'folder': row['folder'],
                'results': dict(row.get('results', {})),
                'details': '\n\n'.join(row['blocks']),
            })
        Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def _export_results(self):
        if self.proxy.rowCount() == 0:
            return
        text = TEXT[self.language]
        target, selected_filter = QFileDialog.getSaveFileName(self, text['export_title'], 'aoni_results.csv', text['export_filter'])
        if not target:
            return
        path = Path(target)
        if path.suffix.casefold() == '.json' or ('JSON' in selected_filter and not path.suffix):
            if not path.suffix:
                path = path.with_suffix('.json')
            self.export_json(path)
        else:
            if not path.suffix:
                path = path.with_suffix('.csv')
            self.export_csv(path)

    def _open_directory(self, directory):
        if directory.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def _copy_row_path(self, row):
        value = str(Path(row['folder']) / row['current']) if row['folder'] else row['current']
        QApplication.clipboard().setText(value)

    def build_context_menu(self, row):
        text = TEXT[self.language]
        menu = QMenu(self)
        folder = Path(row['folder']) if row['folder'] else None
        open_folder = menu.addAction(text['open_folder'])
        open_folder.setEnabled(folder is not None and folder.is_dir())
        open_folder.triggered.connect(lambda checked=False: self._open_directory(folder))
        copy_path = menu.addAction(text['copy_path'])
        copy_path.triggered.connect(lambda checked=False: self._copy_row_path(row))
        menu.addSeparator()
        bak = folder / 'BAK' if folder is not None else None
        open_bak = menu.addAction(text['open_bak'])
        open_bak.setEnabled(bak is not None and bak.is_dir())
        open_bak.triggered.connect(lambda checked=False: self._open_directory(bak))
        discarded = folder / 'DESCARTADOS' if folder is not None else None
        open_discarded = menu.addAction(text['open_discarded'])
        open_discarded.setEnabled(discarded is not None and discarded.is_dir())
        open_discarded.triggered.connect(lambda checked=False: self._open_directory(discarded))
        return menu

    def _show_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        self.table.setCurrentIndex(index)
        self.table.selectRow(index.row())
        source = self.proxy.mapToSource(index)
        if not source.isValid() or not 0 <= source.row() < len(self.rows):
            return
        menu = self.build_context_menu(self.rows[source.row()])
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def show_detail(self,index,*args):
        source=self.proxy.mapToSource(index)
        if not index.isValid() or not source.isValid() or not 0<=source.row()<len(self.rows):
            self.details.clear()
            message = TEXT[self.language]['empty_clean'] if self.has_completed_run and not self.rows else TEXT[self.language]['detail']
            self.detail_caption.setText(message)
            self.details.setPlaceholderText(message)
            return
        row=self.rows[source.row()]; text=TEXT[self.language]
        self.detail_caption.setText(('Detalle de: ' if self.language=='es' else 'Details for: ')+row['current'])
        results='\n'.join(('Nombres internos' if phase=='internal' else 'Archivo')+': '+self.status_text({'status':status}) for phase,status in row['results'].items()) if self.language=='es' else '\n'.join(phase+': '+self.status_text({'status':status}) for phase,status in row['results'].items())
        detail=f"{text['folder']}: {row['folder']}\n{results}\n\n"+'\n\n'.join(row['blocks'])
        if self.language=='es':
            for old,new in [('CURRENT:','ACTUAL:'),('NEW:','NUEVO:'),('FOLDER:','CARPETA:'),('FILE:','ARCHIVO:'),('KEEP:','CONSERVAR:'),('NAME ID ','CAMPO DE NOMBRE '),('COLLECTION:','COLECCIÓN:'),('RENAME:','RENOMBRAR:'),('INTERNAL:','NOMBRES INTERNOS:'),('DUPLICATE:','DUPLICADO:'),('EXTRACT:','EXTRAER:'),('DISCARD:','DESCARTAR:'),('REASON:','MOTIVO:')]:
                detail=re.sub(r'(?m)^(\s*)'+re.escape(old),lambda m:m[1]+new,detail)
        self.details.setPlainText(detail)
