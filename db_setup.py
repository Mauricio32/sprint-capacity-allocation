import sqlite3
import pandas as pd
from datetime import datetime, timedelta

class SprintDatabase:
    def __init__(self):
        self.conn = sqlite3.connect('sprint_data.db')  # Mudando para arquivo persistente
        self.setup_database()
        self.verify_database()
    
    def setup_database(self):
        cursor = self.conn.cursor()
        
        # Verifica se as tabelas já existem
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='developers'")
        if cursor.fetchone() is not None:
            return  # Banco já está configurado
            
        # Criar tabelas
        cursor.executescript("""
            CREATE TABLE developers (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                seniority TEXT NOT NULL,
                active BOOLEAN DEFAULT 1
            );

            CREATE TABLE developer_skills (
                developer_id INTEGER,
                skill TEXT NOT NULL,
                proficiency INTEGER DEFAULT 1,
                FOREIGN KEY (developer_id) REFERENCES developers(id),
                PRIMARY KEY (developer_id, skill)
            );

            CREATE TABLE sprints (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                start_date DATE NOT NULL,
                end_date DATE NOT NULL
            );

            CREATE TABLE sprint_history (
                id INTEGER PRIMARY KEY,
                sprint_id INTEGER,
                developer_id INTEGER,
                story_points INTEGER,
                completed_points INTEGER,
                FOREIGN KEY (sprint_id) REFERENCES sprints(id),
                FOREIGN KEY (developer_id) REFERENCES developers(id)
            );

            CREATE TABLE assignments (
                id INTEGER PRIMARY KEY,
                sprint_number INTEGER NOT NULL,
                task_title TEXT NOT NULL,
                developer_name TEXT NOT NULL,
                story_points INTEGER NOT NULL,
                tags TEXT,
                priority TEXT,
                score REAL,
                origin TEXT DEFAULT 'ai_suggested',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY,
                sprint_number INTEGER NOT NULL,
                task_title TEXT NOT NULL,
                suggested_developer TEXT NOT NULL,
                score REAL,
                projected_load INTEGER,
                target_capacity INTEGER,
                notes TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
        """)
        
        # Inserir dados de exemplo
        devs = [
            (1, 'Lucas', 'junior'),
            (2, 'Carla', 'pleno'),
            (3, 'Renato', 'senior'),
            (4, 'André', 'pleno'),
            (5, 'Juliana', 'senior')
        ]
        cursor.executemany('INSERT INTO developers VALUES (?, ?, ?, 1)', devs)

        skills = [
            (1, 'frontend', 3), (1, 'auth', 2), (1, 'ui', 3),
            (2, 'backend', 4), (2, 'api', 4), (2, 'dados', 3),
            (3, 'db', 5), (3, 'backend', 5), (3, 'performance', 5),
            (4, 'backend', 4), (4, 'api', 4), (4, 'infraestrutura', 4),
            (5, 'arquitetura', 5), (5, 'backend', 5), (5, 'segurança', 4)
        ]
        cursor.executemany('INSERT INTO developer_skills VALUES (?, ?, ?)', skills)

        # Criar sprints passadas
        today = datetime.now()
        sprints = [
            (1, 'Sprint 1', (today - timedelta(days=42)).date(), (today - timedelta(days=28)).date()),
            (2, 'Sprint 2', (today - timedelta(days=28)).date(), (today - timedelta(days=14)).date()),
            (3, 'Sprint 3', (today - timedelta(days=14)).date(), today.date())
        ]
        cursor.executemany('INSERT INTO sprints VALUES (?, ?, ?, ?)', sprints)

        # Histórico de pontos para todos os desenvolvedores
        history = [
            # Sprint 1
            (1, 1, 8, 8), (1, 2, 13, 13), (1, 3, 21, 21),
            (1, 4, 13, 12), (1, 5, 21, 21),
            # Sprint 2
            (2, 1, 13, 8), (2, 2, 13, 13), (2, 3, 21, 21),
            (2, 4, 13, 13), (2, 5, 21, 19),
            # Sprint 3
            (3, 1, 8, 8), (3, 2, 13, 13), (3, 3, 21, 21),
            (3, 4, 13, 13), (3, 5, 21, 20)
        ]
        cursor.executemany('INSERT INTO sprint_history (sprint_id, developer_id, story_points, completed_points) VALUES (?, ?, ?, ?)', history)

        self.conn.commit()

    def get_developer_history(self):
        query = """
        SELECT 
            d.name as Desenvolvedor,
            d.seniority as Senioridade,
            GROUP_CONCAT(DISTINCT ds.skill || '(' || ds.proficiency || ')') as Skills,
            COALESCE(ROUND(AVG(sh.completed_points), 1), 0) as Media_Pontos,
            COALESCE(ROUND(AVG(CAST(sh.completed_points AS FLOAT) / NULLIF(sh.story_points, 0)) * 100, 1), 0) as Taxa_Conclusao
        FROM developers d
        LEFT JOIN developer_skills ds ON d.id = ds.developer_id
        INNER JOIN sprint_history sh ON d.id = sh.developer_id
        WHERE d.active = 1
        GROUP BY d.id
        ORDER BY d.name
        """
        return pd.read_sql_query(query, self.conn)

    def save_assignments(self, sprint_number: int, assignments_df: pd.DataFrame):
        """Salva as alocações sugeridas pela IA no banco de dados."""
        try:
            cursor = self.conn.cursor()
            
            # Converte o DataFrame em uma lista de tuplas para inserção
            assignments_data = [
                (sprint_number, row['Tarefa'], row['Responsável'], 
                 int(row['Story Points (Fib.)']), row.get('Tags', ''),
                 row.get('Prioridade', ''), float(row.get('Score', 0.0)))
                for _, row in assignments_df.iterrows()
            ]
            
            # Insere os dados na tabela assignments
            cursor.executemany("""
                INSERT INTO assignments 
                (sprint_number, task_title, developer_name, story_points, tags, priority, score)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, assignments_data)
            
            self.conn.commit()
            print(f"✅ Salvou {len(assignments_data)} alocações para sprint {sprint_number}")
        except Exception as e:
            print(f"❌ Erro ao salvar alocações: {str(e)}")
            raise e

    def save_audit_log(self, sprint_number: int, audit_df: pd.DataFrame):
        """Salva o log de auditoria da IA no banco de dados."""
        cursor = self.conn.cursor()
        
        # Converte o DataFrame em uma lista de tuplas para inserção
        audit_data = [
            (sprint_number, row['Tarefa'], row['Sugerido para'],
             float(row['Score']), int(row['Carga projetada']),
             int(row['Capacidade alvo']), row['Notas'])
            for _, row in audit_df.iterrows()
        ]
        
        # Insere os dados na tabela audit_log
        cursor.executemany("""
            INSERT INTO audit_log 
            (sprint_number, task_title, suggested_developer, score, 
             projected_load, target_capacity, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, audit_data)
        
        self.conn.commit()

    def get_sprint_assignments(self, sprint_number: int) -> pd.DataFrame:
        """Recupera as alocações sugeridas para uma sprint específica."""
        try:
            print(f"🔍 Buscando alocações para sprint {sprint_number}")
            query = """
            SELECT task_title as Tarefa, developer_name as Responsável,
                   story_points as 'Story Points (Fib.)', tags as Tags,
                   priority as Prioridade, score as Score, 
                   datetime(created_at) as 'Data Sugestão'
            FROM assignments
            WHERE sprint_number = ?
            ORDER BY created_at DESC
            """
            df = pd.read_sql_query(query, self.conn, params=[sprint_number])
            print(f"📊 Encontradas {len(df)} alocações")
            
            # Debug: mostrar algumas linhas se houver dados
            if not df.empty:
                print("\nPrimeiras alocações encontradas:")
                print(df.head().to_string())
                df['Data Sugestão'] = pd.to_datetime(df['Data Sugestão'])
            return df
        except Exception as e:
            print(f"❌ Erro ao buscar alocações: {str(e)}")
            raise e

    def get_sprint_audit_log(self, sprint_number: int) -> pd.DataFrame:
        """Recupera o log de auditoria para uma sprint específica."""
        query = """
        SELECT task_title as Tarefa, suggested_developer as 'Sugerido para',
               score as Score, projected_load as 'Carga projetada',
               target_capacity as 'Capacidade alvo', notes as Notas,
               datetime(created_at) as 'Data Análise'
        FROM audit_log
        WHERE sprint_number = ?
        ORDER BY created_at DESC
        """
        df = pd.read_sql_query(query, self.conn, params=[sprint_number])
        if not df.empty:
            df['Data Análise'] = pd.to_datetime(df['Data Análise'])
        return df

    def clear_allocation_history(self) -> None:
        """Limpa o histórico de alocações e audit log."""
        try:
            self.conn.execute("DELETE FROM assignments")
            self.conn.execute("DELETE FROM audit_log")
            self.conn.commit()
            print("🧹 Histórico de alocações e audit log limpos com sucesso!")
        except Exception as e:
            print(f"Erro ao limpar histórico: {e}")
            self.conn.rollback()

    def explain_audit_changes(self, sprint_number: int, latest_changes_only: bool = True) -> str:
        """
        Gera uma explicação em linguagem natural das mudanças no audit log.
        
        Args:
            sprint_number: Número da sprint para analisar
            latest_changes_only: Se True, analisa apenas a última rodada de mudanças
        """
        audit = self.get_sprint_audit_log(sprint_number)
        if audit.empty:
            return "Nenhuma mudança registrada para esta sprint."
            
        if latest_changes_only:
            # Pega apenas a última rodada de mudanças
            latest_datetime = audit['Data Análise'].max()
            audit = audit[audit['Data Análise'] == latest_datetime]
        
        # Analisa padrões nas mudanças
        summary = []
        
        # 1. Analisa sobrecargas e sugere repriorizações
        sobrecargas = audit[audit['Carga projetada'] > audit['Capacidade alvo']]
        if not sobrecargas.empty:
            pessoas = sobrecargas['Sugerido para'].unique()
            summary.append(f"⚠️ Detectadas possíveis sobrecargas para: {', '.join(pessoas)}")
            
            # Para cada pessoa sobrecarregada, sugere itens que poderiam ser repriorizados
            for pessoa in pessoas:
                tarefas_pessoa = audit[audit['Sugerido para'] == pessoa]
                
                # Extrai prioridade da string da tarefa e cria coluna temporária
                def extract_priority(task_name):
                    if 'P0' in str(task_name): return 0
                    if 'P1' in str(task_name): return 1
                    if 'P2' in str(task_name): return 2
                    return 3  # P3 ou sem prioridade explícita
                
                # Adiciona coluna temporária de prioridade
                tarefas_pessoa = tarefas_pessoa.copy()
                tarefas_pessoa['priority_temp'] = tarefas_pessoa['Tarefa'].apply(extract_priority)
                
                # Ordena tarefas por prioridade extraída e carga
                tarefas_sorted = tarefas_pessoa.sort_values(
                    by=['priority_temp', 'Carga projetada'],
                    ascending=[True, True]  # Maior prioridade (P2/P3) primeiro, menos pontos primeiro
                )
                
                # Encontra tarefas não-P0 que poderiam ser movidas
                tarefas_movidas = []
                pontos_excesso = tarefas_pessoa['Carga projetada'].iloc[0] - tarefas_pessoa['Capacidade alvo'].iloc[0]
                pontos_acumulados = 0
                
                for _, tarefa in tarefas_sorted.iterrows():
                    if tarefa['priority_temp'] > 0:  # Ignora P0s
                        pontos = tarefa['Carga projetada']  # Já é o número de pontos
                        pontos_acumulados += pontos
                        tarefas_movidas.append(f"- {tarefa['Tarefa']} ({pontos} pts)")
                        if pontos_acumulados >= pontos_excesso:
                            break
                
                if tarefas_movidas:
                    summary.append(f"\n📋 Sugestões de repriorização para {pessoa}:")
                    summary.append("As seguintes tarefas poderiam ser movidas para próxima sprint:")
                    summary.extend(tarefas_movidas)
                    summary.append(f"Total de pontos que seriam removidos: {pontos_acumulados:.1f}")
                else:
                    summary.append(f"\n⚠️ {pessoa} está com sobrecarga principalmente em tarefas P0, "
                                 "considere redistribuir algumas P0s entre outros desenvolvedores")
        
        # 2. Analisa alocações por afinidade
        altas_afinidades = audit[audit['Score'] > 0.7]
        if not altas_afinidades.empty:
            matches = [f"{row['Sugerido para']} → {row['Tarefa']}" 
                      for _, row in altas_afinidades.head(3).iterrows()]
            summary.append(f"✨ Melhores matches por afinidade:\n" + "\n".join(matches))
        
        # 3. Analisa padrões de distribuição
        distribuicao = audit.groupby('Sugerido para').agg({
            'Carga projetada': 'max',
            'Capacidade alvo': 'first'
        }).reset_index()
        distribuicao['taxa_ocupacao'] = distribuicao['Carga projetada'] / distribuicao['Capacidade alvo']
        
        # Identifica desequilíbrios
        desbalanceados = distribuicao[
            (distribuicao['taxa_ocupacao'] < 0.7) | 
            (distribuicao['taxa_ocupacao'] > 1.2)
        ]
        if not desbalanceados.empty:
            for _, row in desbalanceados.iterrows():
                taxa = row['taxa_ocupacao'] * 100
                if taxa < 70:
                    summary.append(f"📉 {row['Sugerido para']} está com baixa ocupação ({taxa:.1f}%)")
                elif taxa > 120:
                    summary.append(f"📈 {row['Sugerido para']} está com alta ocupação ({taxa:.1f}%)")
        
        # 4. Analisa ajustes por senioridade
        for _, row in audit.iterrows():
            if "ajuste_senioridade" in row['Notas']:
                nota = row['Notas'].lower()
                if "junior" in nota and "alta" in nota:
                    summary.append(f"🎯 Tarefa complexa direcionada para júnior: {row['Tarefa']}")
        
        return "\n\n".join(summary) if summary else "Nenhum padrão significativo identificado nas mudanças."

    def verify_database(self):
        """Verifica se todas as tabelas foram criadas corretamente."""
        cursor = self.conn.cursor()
        
        # Lista todas as tabelas
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cursor.fetchall()
        print("\n🔍 Tabelas encontradas no banco:")
        for table in tables:
            print(f"- {table[0]}")
            
            # Mostra estrutura de cada tabela
            cursor.execute(f"PRAGMA table_info({table[0]})")
            columns = cursor.fetchall()
            for col in columns:
                print(f"  └─ {col[1]} ({col[2]})")
            
            # Conta registros em cada tabela
            cursor.execute(f"SELECT COUNT(*) FROM {table[0]}")
            count = cursor.fetchone()[0]
            print(f"  └─ {count} registros\n")

# Teste do banco
if __name__ == "__main__":
    db = SprintDatabase()
    df = db.get_developer_history()
    
    print("\nHistórico de Desenvolvedores:")
    print("\nDesenvolvedor | Senioridade | Média Pts | Taxa Conclusão | Skills")
    print("-" * 90)
    for _, row in df.iterrows():
        print(f"{row['Desenvolvedor']:<12} | {row['Senioridade']:<10} | {row['Media_Pontos']:>9.1f} | {row['Taxa_Conclusao']:>13.1f}% | {row['Skills'][:40]}...")
