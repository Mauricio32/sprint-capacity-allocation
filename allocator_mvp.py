#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
allocator_mvp.py
----------------
MVP de alocação "IA" para Sprint 4.
- Lê backlog planejado de um Excel (aba S4_Planejado)
- Calcula afinidade por tags (Jaccard) + ajuste por senioridade x complexidade
- Respeita capacidade alvo (média móvel) e limite de P0 por pessoa
- Gera alocação sugerida + audit log + resumo antes/depois

Uso:
    python allocator_mvp.py --in sprint4_antes_depois.xlsx --out sprint4_ai_out.xlsx

Requisitos:
    pip install pandas openpyxl xlsxwriter
"""

import argparse
import os
from collections import defaultdict
from typing import Dict, Set, List

import pandas as pd

# ---------------- Config padrão ----------------
def load_historical_data() -> pd.DataFrame:
    """Carrega dados históricos das sprints anteriores do banco SQLite"""
    try:
        from db_setup import SprintDatabase
        db = SprintDatabase()
        historical = db.get_developer_history()
        # Converter o DataFrame para o formato esperado e incluir taxa de conclusão
        return pd.DataFrame({
            'Responsável': historical['Desenvolvedor'],
            'Story Points (Fib.)': historical['Media_Pontos'],
            'Taxa_Conclusao': historical['Taxa_Conclusao']
        })
    except Exception as e:
        print(f"Erro ao carregar histórico do banco: {e}")
        return pd.DataFrame()

def calculate_capacity_target(planned: pd.DataFrame, file_path: str = None) -> Dict[str, int]:
    """Calcula capacidade baseada na média histórica + 20% de margem"""
    # Carrega histórico do banco SQLite
    historical = load_historical_data()
    
    if not historical.empty:
        # Usa média histórica como base
        capacity = historical.groupby("Responsável")["Story Points (Fib.)"].mean()
    else:
        # Fallback: usa apenas dados atuais se não houver histórico
        capacity = planned.groupby("Responsável")["Story Points (Fib.)"].mean().round().astype(int)
    
    return {person: int(points * 1.2) for person, points in capacity.items()}

TOLERANCE = 2
LIMIT_P0_PER_PERSON = 1

PEOPLE_TAGS: Dict[str, Set[str]] = {
    "Lucas": {"frontend", "auth", "ui", "responsividade", "testes"},
    "Carla": {"backend", "api", "dados", "relatórios", "dashboard", "notificações"},
    "Renato": {"db", "pagamentos", "segurança", "performance", "backend"},
    "André": {"backend", "api", "integrações", "infraestrutura", "exportação", "relatórios"},
    "Juliana": {"arquitetura", "segurança", "backend", "testes", "performance"}
}
SENIORITY = {
    "Lucas": "junior",
    "Carla": "pleno",
    "Renato": "senior",
    "André": "pleno",
    "Juliana": "senior"
}

# ---------------- Funções utilitárias ----------------
def parse_tags(tag_str: str) -> Set[str]:
    return {t.strip() for t in str(tag_str).split(",") if t.strip()}

def jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    uni = len(a | b)
    return inter / uni if uni else 0.0

def seniority_adjust(person: str, story_points: int) -> float:
    role = SENIORITY.get(person, "pleno")
    if story_points >= 13:
        comp = "alta"
    elif story_points >= 8:
        comp = "media"
    else:
        comp = "baixa"
    bonus = 0.0
    if role == "senior" and comp == "alta":
        bonus += 0.15
    if role == "junior" and comp == "alta":
        bonus -= 0.20
    return bonus

def load_or_create_input(path_in: str) -> pd.DataFrame:
    if os.path.exists(path_in):
        return pd.read_excel(path_in, sheet_name="S4_Planejado")
    return pd.DataFrame(columns=["Tarefa", "Responsável", "Função", "Story Points (Fib.)", "Tags", "Prioridade", "Status"])

def suggest_allocation(planned: pd.DataFrame, file_path: str = None):
    """
    Sugere alocação de tarefas garantindo que:
    1. Ninguém fique com zero pontos
    2. Tarefas críticas (P0/P1) sejam alocadas para as pessoas mais adequadas
    3. Pessoas com problemas de execução recebam tarefas mais adequadas ao seu nível
    """
    MIN_POINTS = 5  # Mínimo de pontos por sprint
    priority_order = {"P0":0,"P1":1,"P2":2}
    current_load = defaultdict(int)
    p0_count = defaultdict(int)
    capacity_target = calculate_capacity_target(planned, file_path if file_path else "exemplo_sprint_planejamento.xlsx")
    
    # Carrega histórico incluindo taxa de conclusão
    historical = load_historical_data()
    taxa_conclusao = {}
    if not historical.empty:
        taxa_conclusao = dict(zip(historical['Responsável'], historical['Taxa_Conclusao']))
    
    # Divide as tarefas por prioridade
    p0_p1_tasks = planned[planned['Prioridade'].str.upper().isin(['P0', 'P1'])] if 'Prioridade' in planned.columns else pd.DataFrame()
    p2_tasks = planned[~planned.index.isin(p0_p1_tasks.index)]
    
    def calculate_score(person, task, force_allocation=False):
        t_points = int(task["Story Points (Fib.)"])
        t_priority = str(task["Prioridade"]).upper() if pd.notna(task["Prioridade"]) else "P2"
        t_tags = parse_tags(task["Tags"])
        
        # Base score: afinidade por tags
        score = jaccard(t_tags, PEOPLE_TAGS[person])
        
        # Ajuste por senioridade
        ajuste_senior = seniority_adjust(person, t_points)
        score += ajuste_senior
        
        # Carga e capacidade
        projected = current_load[person] + t_points
        cap = capacity_target.get(person, 13)
        taxa_ocupacao = projected / cap if cap > 0 else 1
        
        # Penalizações e bônus por carga
        MAX_POINTS = 21  # Máximo de pontos por sprint
        if projected > MAX_POINTS:
            # Penalização exponencial para desencorajar fortemente ultrapassar o máximo
            score -= 2.0 * ((projected - MAX_POINTS) / 5) ** 2
        elif taxa_ocupacao > 1 + (TOLERANCE / cap):
            score -= 0.3 * (taxa_ocupacao - 1)
        elif taxa_ocupacao < 0.7:
            score += 0.1 * (0.7 - taxa_ocupacao)
            
        # Taxa de conclusão histórica
        taxa_concl = taxa_conclusao.get(person, 100) / 100
        ajuste_conclusao = 0.2 * (taxa_concl - 0.8) if taxa_concl > 0.8 else -0.3 * (0.8 - taxa_concl)
        score += ajuste_conclusao
        
        # P0 em não seniores
        if t_priority == "P0" and SENIORITY.get(person) != "senior" and p0_count[person] >= LIMIT_P0_PER_PERSON:
            score -= 0.5
            
        # Se estamos forçando alocação para garantir pontos mínimos
        if force_allocation:
            score += 100.0  # Bônus extremamente alto
            
        return (score, projected, cap, ajuste_senior, taxa_ocupacao, taxa_concl)
    
    suggest_rows = []
    audit_rows = []
    
    # Primeira passada: aloca P0 e P1 normalmente
    for _, task in p0_p1_tasks.iterrows():
        scores = []
        for person in PEOPLE_TAGS.keys():
            scores.append((person, *calculate_score(person, task)))
        
        # Escolhe melhor pessoa
        best = max(scores, key=lambda x: x[1])
        person, score, projected, cap, ajuste_senior, taxa_ocupacao, taxa_concl = best
        
        # Registra alocação
        current_load[person] += int(task["Story Points (Fib.)"])
        if str(task["Prioridade"]).upper() == "P0":
            p0_count[person] += 1
            
        suggest_rows.append({
            "Tarefa": task["Tarefa"],
            "Responsável": person,
            "Story Points (Fib.)": int(task["Story Points (Fib.)"]),
            "Tags": task["Tags"],
            "Prioridade": task["Prioridade"],
            "Score": round(score, 3)
        })
        
        # Registra auditoria mais detalhada
        audit_rows.append({
            "Tarefa": task["Tarefa"],
            "Sugerido para": person,
            "Score": round(score, 3),
            "Carga projetada": projected,
            "Capacidade alvo": cap,
            "Notas": (
                f"ajuste_senioridade={round(ajuste_senior,2)}; "
                f"taxa_ocupacao={round(taxa_ocupacao*100,1)}%; "
                f"taxa_conclusao={round(taxa_concl*100,1)}%"
            )
        })
    
    # Verifica quem está sem pontos após P0/P1
    df_temp = pd.DataFrame(suggest_rows)
    sem_pontos = check_zero_points(df_temp) if not df_temp.empty else set(PEOPLE_TAGS.keys())
    
    # Segunda passada: garante pontos mínimos com P2
    for _, task in p2_tasks.iterrows():
        scores = []
        for person in PEOPLE_TAGS.keys():
            # Se ainda tem gente sem pontos, força alocação para eles
            force = person in sem_pontos
            scores.append((person, *calculate_score(person, task, force)))
        
        # Filtra para pessoas sem pontos se houver
        if sem_pontos:
            scores_filtrados = [s for s in scores if s[0] in sem_pontos]
            if scores_filtrados:
                scores = scores_filtrados
        
        # Escolhe melhor pessoa
        best = max(scores, key=lambda x: x[1])
        person, score, projected, cap, ajuste_senior, taxa_ocupacao, taxa_concl = best
        
        # Registra alocação
        current_load[person] += int(task["Story Points (Fib.)"])
        
        # Se a pessoa recebeu pontos, remove da lista
        if person in sem_pontos:
            sem_pontos.discard(person)
            
        suggest_rows.append({
            "Tarefa": task["Tarefa"],
            "Responsável": person,
            "Story Points (Fib.)": int(task["Story Points (Fib.)"]),
            "Tags": task["Tags"],
            "Prioridade": task["Prioridade"],
            "Score": round(score, 3)
        })
        
        # Registra auditoria mais detalhada
        audit_rows.append({
            "Tarefa": task["Tarefa"],
            "Sugerido para": person,
            "Score": round(score, 3),
            "Carga projetada": projected,
            "Capacidade alvo": cap,
            "Notas": (
                f"ajuste_senioridade={round(ajuste_senior,2)}; "
                f"taxa_ocupacao={round(taxa_ocupacao*100,1)}%; "
                f"taxa_conclusao={round(taxa_concl*100,1)}%"
            )
        })
    return pd.DataFrame(suggest_rows), pd.DataFrame(audit_rows)

def analyze_junior_development(junior_name: str = "Lucas") -> dict:
    """
    Analisa o desenvolvimento do júnior e sugere ações de mentoria e pareamento.
    Retorna um dicionário com análises e recomendações.
    """
    from db_setup import SprintDatabase
    db = SprintDatabase()
    historical = db.get_developer_history()
    
    # Obtém dados do júnior
    junior_data = historical[historical['Desenvolvedor'] == junior_name].iloc[0]
    junior_skills = {skill.split('(')[0] for skill in junior_data['Skills'].split(',')}
    junior_points = float(junior_data['Media_Pontos'])
    junior_taxa = float(junior_data['Taxa_Conclusao'])
    
    # Define metas de desenvolvimento
    target_points = 12  # Meta de pontos por sprint
    target_taxa = 95   # Meta de taxa de conclusão
    
    # Encontra seniors e plenos com habilidades complementares
    mentores_potenciais = []
    for dev, dev_data in historical.iterrows():
        if dev_data['Desenvolvedor'] == junior_name:
            continue
            
        if dev_data['Senioridade'] in ['senior', 'pleno']:
            mentor_skills = {skill.split('(')[0] for skill in dev_data['Skills'].split(',')}
            
            # Calcula métricas de compatibilidade
            skill_overlap = len(junior_skills & mentor_skills)
            new_skills = len(mentor_skills - junior_skills)
            mentor_points = float(dev_data['Media_Pontos'])
            mentor_taxa = float(dev_data['Taxa_Conclusao'])
            
            # Calcula score de compatibilidade
            score = (
                0.3 * (skill_overlap / len(junior_skills)) +  # Sobreposição de skills (30%)
                0.2 * (new_skills / len(mentor_skills)) +     # Novas skills para aprender (20%)
                0.3 * (mentor_taxa / 100) +                   # Taxa de conclusão do mentor (30%)
                0.2 * (min(mentor_points/target_points, 1.5)) # Pontos do mentor, com cap em 1.5x a meta (20%)
            )
            
            mentores_potenciais.append({
                'nome': dev_data['Desenvolvedor'],
                'senioridade': dev_data['Senioridade'],
                'score': round(score, 3),
                'skills_compartilhadas': junior_skills & mentor_skills,
                'skills_para_aprender': mentor_skills - junior_skills,
                'media_pontos': mentor_points,
                'taxa_conclusao': mentor_taxa
            })
    
    # Ordena mentores por score
    mentores_potenciais.sort(key=lambda x: x['score'], reverse=True)
    
    # Analisa gaps de desenvolvimento
    gaps = []
    if junior_points < target_points:
        gaps.append(f"Capacidade atual ({junior_points} pts) está {round(target_points - junior_points, 1)} pontos abaixo da meta")
    if junior_taxa < target_taxa:
        gaps.append(f"Taxa de conclusão ({junior_taxa}%) está {round(target_taxa - junior_taxa, 1)}% abaixo da meta")
    
    return {
        'desenvolvedor': {
            'nome': junior_name,
            'media_pontos': junior_points,
            'taxa_conclusao': junior_taxa,
            'skills_atuais': junior_skills
        },
        'metas': {
            'pontos': target_points,
            'taxa_conclusao': target_taxa,
            'gaps': gaps
        },
        'mentores_sugeridos': mentores_potenciais[:2],  # Sugere os 2 melhores matches
        'recomendacoes': [
            f"Pair programming com {mentores_potenciais[0]['nome']} focando em {', '.join(list(mentores_potenciais[0]['skills_para_aprender'])[:3])}",
            f"Revisar código com {mentores_potenciais[1]['nome']} para melhorar práticas em {', '.join(list(mentores_potenciais[1]['skills_compartilhadas'])[:2])}",
            "Começar com tarefas menores nas novas skills e aumentar gradualmente",
            "Documentar lições aprendidas após cada pareamento"
        ]
    }

def check_zero_points(suggested: pd.DataFrame) -> set:
    """Retorna o conjunto de pessoas que estão com zero pontos nas sugestões"""
    points_per_person = suggested.groupby("Responsável")["Story Points (Fib.)"].sum()
    return {person for person in PEOPLE_TAGS.keys() if person not in points_per_person or points_per_person[person] == 0}

def build_summary(planned: pd.DataFrame, suggested: pd.DataFrame) -> pd.DataFrame:
    tot_before = planned.groupby("Responsável")["Story Points (Fib.)"].sum().rename("Total Planejado")
    tot_after = suggested.groupby("Responsável")["Story Points (Fib.)"].sum().rename("Total IA")
    totals = pd.concat([tot_before, tot_after], axis=1).fillna(0)
    totals["Delta"] = totals["Total IA"] - totals["Total Planejado"]
    
    # Adiciona coluna de alerta para pontos abaixo do mínimo ou acima do máximo
    MIN_POINTS = 5   # Mínimo de pontos por sprint
    MAX_POINTS = 21  # Máximo de pontos por sprint
    
    def get_alert(points):
        alerts = []
        if points < MIN_POINTS:
            alerts.append("⚠️ Abaixo do mínimo!")
        if points > MAX_POINTS:
            alerts.append("🚨 Sobrecarga!")
        return " ".join(alerts)
    
    totals["Alerta"] = totals["Total IA"].apply(get_alert)
    
    return totals.reset_index().rename(columns={"index":"Responsável"})

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="path_in", default="sprint4_antes_depois.xlsx")
    parser.add_argument("--out", dest="path_out", default="sprint4_ai_out.xlsx")
    args = parser.parse_args()
    planned = load_or_create_input(args.path_in)
    suggested, audit = suggest_allocation(planned)
    totals = build_summary(planned, suggested)
    with pd.ExcelWriter(args.path_out, engine="xlsxwriter") as writer:
        planned.to_excel(writer, sheet_name="S4_Planejado", index=False)
        suggested.to_excel(writer, sheet_name="S4_SugeridoIA", index=False)
        totals.to_excel(writer, sheet_name="Resumo", index=False)
        audit.to_excel(writer, sheet_name="Audit_Log", index=False)
    print(f"[OK] Gerado: {args.path_out}")

if __name__ == "__main__":
    main()
