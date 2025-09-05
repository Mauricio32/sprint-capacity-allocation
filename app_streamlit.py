
import io
import pandas as pd
import streamlit as st

import importlib.util
from pathlib import Path
from db_setup import SprintDatabase

# Initialize database
db = SprintDatabase()

# Dynamic import of allocator_mvp.py sitting next to this file
spec = importlib.util.spec_from_file_location("allocator_mvp", str(Path(__file__).parent / "allocator_mvp.py"))
allocator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(allocator)

st.set_page_config(page_title="Allocator IA", layout="wide")

with st.sidebar:
    st.header("📅 Sprint")
    sprint_number = st.number_input("Número da Sprint", min_value=1, max_value=52, value=4, step=1)
    
    st.subheader("Upload de backlog")
    up = st.file_uploader(f"Excel", type=["xlsx"])

# Valores fixos
allocator.TOLERANCE = 2  # Tolerância de capacidade fixa em 2 pontos
allocator.LIMIT_P0_PER_PERSON = 0  # Limite de P0 para não senior fixo em 0

st.title(f"🔧 Protótipo — Alocação IA (Sprint {sprint_number})")
st.caption("MVP: afinidade por tags (Jaccard) + ajuste por senioridade + capacidade alvo + proteções")

# Load planned sheet
if up is not None:
    try:
        planned = pd.read_excel(up, sheet_name=f"S{sprint_number}_Planejado")
    except Exception as e:
        st.error(f"Erro ao ler o arquivo: {str(e)}")
        planned = allocator.load_or_create_input("")
else:
    planned = allocator.load_or_create_input("")
    st.warning(f"⚠️ Para começar, faça o upload do arquivo Excel com o planejamento da sprint na aba 'S{sprint_number}_Planejado'.\n\n" + 
               "O arquivo deve conter as seguintes colunas:\n" +
               "- Tarefa\n" +
               "- Responsável\n" +
               "- Função\n" +
               "- Story Points (Fib.)\n" +
               "- Tags\n" +
               "- Prioridade\n" +
               "- Status")

# Armazena o último upload na sessão do Streamlit
if 'last_upload' not in st.session_state:
    st.session_state['last_upload'] = None

# Run suggestion only if we have data
if not planned.empty:
    suggested, audit = allocator.suggest_allocation(planned)
    totals = allocator.build_summary(planned, suggested)
    
    # Verifica se houve novo upload
    new_upload = st.session_state['last_upload'] != up
    
    # Salva os resultados no banco de dados se houve mudança
    if new_upload:
        try:
            # Adiciona informação sobre os parâmetros nas notas de auditoria
            audit['Notas'] = audit['Notas'].astype(str) + "; configuração padrão"
            
            db.save_assignments(sprint_number, suggested)
            db.save_audit_log(sprint_number, audit)
            
            st.success("✅ Resultados do novo arquivo salvos no banco de dados com sucesso!")
                
            # Atualiza o estado
            st.session_state['last_upload'] = up
        except Exception as e:
            st.error(f"Erro ao salvar no banco de dados: {str(e)}")
else:
    suggested = pd.DataFrame(columns=["Tarefa", "Responsável", "Story Points (Fib.)", "Tags", "Prioridade", "Score"])
    audit = pd.DataFrame(columns=["Tarefa", "Sugerido para", "Score", "Carga projetada", "Capacidade alvo", "Notas"])
    totals = pd.DataFrame(columns=["Responsável", "Total Planejado", "Total IA", "Delta"])

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📄 Planejado", 
    "🤖 Sugerido IA", 
    "� Resumo da Sprint",
    "�📊 Resumo por Dev",     
    "📈 Histórico", 
    "👨‍🎓 Desenvolvimento"
])

with tab1:
    st.subheader("Backlog Planejado")
    if not planned.empty:
        st.dataframe(planned, use_container_width=True)
    else:
        st.info("Nenhum dado planejado disponível. Use o uploader no menu lateral para importar o planejamento da sprint.")

with tab2:
    st.subheader("Alocação Sugerida pela IA")
    if not planned.empty:
        st.dataframe(suggested, use_container_width=True)
    else:
        st.info("A IA fornecerá sugestões após o upload do planejamento da sprint.")

with tab3:
    st.subheader("📈 Resumo da Sprint")
    if not planned.empty:
        # Big numbers em cards
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            total_pontos = suggested['Story Points (Fib.)'].sum()
            st.metric("Total de Pontos", f"{total_pontos:.0f}")
            
        with col2:
            total_tarefas = len(suggested)
            st.metric("Total de Tarefas", total_tarefas)
            
        with col3:
            # Detecta P0s tanto em Tarefa quanto em Prioridade
            p0_tasks = suggested[
                suggested['Tarefa'].str.contains('P0', na=False) |
                suggested['Prioridade'].str.contains('P0', na=False, case=False)
            ]
            p0_points = p0_tasks['Story Points (Fib.)'].sum()
            st.metric("Pontos em P0", f"{p0_points:.0f}", f"{(p0_points/total_pontos*100):.1f}% do total")
            
        with col4:
            devs_count = suggested['Responsável'].nunique()
            media_pontos = total_pontos / devs_count
            st.metric("Média de Pontos/Dev", f"{media_pontos:.1f}")
        
        # Análise de prioridades
        st.subheader("🎯 Análise de Prioridades")
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("**Distribuição por Prioridade**")
            # Detecta prioridades tanto na coluna Tarefa quanto na coluna Prioridade
            prioridades = {
                'P0': (suggested['Tarefa'].str.contains('P0', na=False) | 
                      suggested['Prioridade'].str.contains('P0', na=False, case=False)).sum(),
                'P1': (suggested['Tarefa'].str.contains('P1', na=False) | 
                      suggested['Prioridade'].str.contains('P1', na=False, case=False)).sum(),
                'P2': (suggested['Tarefa'].str.contains('P2', na=False) | 
                      suggested['Prioridade'].str.contains('P2', na=False, case=False)).sum(),
                'P3': (suggested['Tarefa'].str.contains('P3', na=False) | 
                      suggested['Prioridade'].str.contains('P3', na=False, case=False)).sum()
            }
            
            # Criar DataFrame para o gráfico
            df_prioridades = pd.DataFrame(list(prioridades.items()), columns=['Prioridade', 'Quantidade'])
            st.bar_chart(df_prioridades.set_index('Prioridade'))
            
        with col2:
            st.markdown("**Tarefas Críticas (P0)**")
            # Mostra tarefas P0, incluindo aquelas marcadas na coluna Prioridade
            if not p0_tasks.empty:
                for _, task in p0_tasks.iterrows():
                    prioridade_info = f" (Prioridade: {task['Prioridade']})" if 'Prioridade' in task and pd.notna(task['Prioridade']) else ""
                    st.markdown(f"- {task['Tarefa']} → {task['Responsável']} ({task['Story Points (Fib.)']} pts){prioridade_info}")
            else:
                st.info("Não há tarefas P0 nesta sprint")
        
        # Análise de capacidade
        st.subheader("⚖️ Análise de Capacidade")
        
        # Constantes
        MIN_POINTS = 5
        MAX_POINTS = 21
        
        # Identificar pessoas com sobrecarga/baixa carga
        df_carga = totals.copy()
        df_carga['Status'] = 'Normal'
        df_carga.loc[df_carga['Total IA'] < MIN_POINTS, 'Status'] = 'Baixa'
        df_carga.loc[df_carga['Total IA'] > MAX_POINTS, 'Status'] = 'Alta'
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("**Distribuição de Carga**")
            # Criar gráfico de barras com cores diferentes
            cores = {'Baixa': '🔵', 'Normal': '✅', 'Alta': '🔴'}
            for _, row in df_carga.iterrows():
                st.markdown(f"{cores[row['Status']]} {row['Responsável']}: {row['Total IA']:.1f} pts")
        
        with col2:
            st.markdown("**Sugestões de Ajuste**")
            
            # Verificar sobrecargas
            sobrecargas = df_carga[df_carga['Status'] == 'Alta']
            if not sobrecargas.empty:
                st.markdown("🔴 **Ações para resolver sobrecargas:**")
                for _, dev in sobrecargas.iterrows():
                    tarefas_dev = suggested[suggested['Responsável'] == dev['Responsável']]
                    # Ordenar por prioridade (assumindo que P0 é mais prioritário)
                    tarefas_dev['prioridade'] = tarefas_dev['Tarefa'].apply(
                        lambda x: 0 if 'P0' in str(x) else (
                            1 if 'P1' in str(x) else (
                                2 if 'P2' in str(x) else 3
                            )
                        )
                    )
                    tarefas_mover = tarefas_dev.sort_values('prioridade', ascending=False).head(2)
                    st.markdown(f"Para **{dev['Responsável']}** considere mover:")
                    for _, task in tarefas_mover.iterrows():
                        st.markdown(f"  - {task['Tarefa']} ({task['Story Points (Fib.)']} pts)")
            
            # Verificar baixa carga
            baixa_carga = df_carga[df_carga['Status'] == 'Baixa']
            if not baixa_carga.empty:
                st.markdown("\n🔵 **Devs que podem receber mais tarefas:**")
                for _, dev in baixa_carga.iterrows():
                    pontos_disponiveis = MIN_POINTS - dev['Total IA']
                    st.markdown(f"- {dev['Responsável']} pode receber mais {pontos_disponiveis:.1f} pts")
        
        # Tags mais comuns
        st.subheader("🏷️ Tags mais Comuns")
        all_tags = []
        for tags in suggested['Tags'].dropna():
            if isinstance(tags, str):
                all_tags.extend([tag.strip() for tag in tags.split(',')])
        
        if all_tags:
            from collections import Counter
            tag_counts = Counter(all_tags)
            df_tags = pd.DataFrame(list(tag_counts.items()), columns=['Tag', 'Quantidade'])
            df_tags = df_tags.sort_values('Quantidade', ascending=False).head(10)
            
            st.bar_chart(df_tags.set_index('Tag'))
            
            # Mostrar proporção de cada tag
            st.markdown("\n**Distribuição de Conhecimento Necessário:**")
            total_tags = sum(tag_counts.values())
            for tag, count in tag_counts.most_common(5):
                percentage = (count / total_tags) * 100
                st.markdown(f"- {tag}: {percentage:.1f}% das tarefas")
        
with tab4:
    st.subheader("Antes vs Depois (por pessoa)")
    if not planned.empty:
        # Constantes
        MIN_POINTS = 5
        MAX_POINTS = 21
        
        # Verifica pessoas com alertas
        pessoas_abaixo = totals[totals["Total IA"] < MIN_POINTS]["Responsável"].tolist()
        pessoas_acima = totals[totals["Total IA"] > MAX_POINTS]["Responsável"].tolist()
        
        # Mostra alertas
        if pessoas_abaixo:
            st.warning(f"⚠️ Atenção: {', '.join(pessoas_abaixo)} estão abaixo do mínimo de {MIN_POINTS} pontos por sprint!")
            
        if pessoas_acima:
            st.error(f"🚨 Alerta de Sobrecarga: {', '.join(pessoas_acima)} estão com mais de {MAX_POINTS} pontos por sprint!")
        
        # Mostra o DataFrame com os totais
        st.dataframe(totals, use_container_width=True)
        
        # Simple bar charts com linhas de referência
        chart_data = totals.set_index("Responsável")[["Total Planejado","Total IA"]]
        st.bar_chart(chart_data)
        
        # Legenda com limites
        st.info(f"""
        ℹ️ Limites de pontos por sprint:
        - Mínimo: {MIN_POINTS} pontos (para manter todos ativos e desenvolvendo)
        - Máximo: {MAX_POINTS} pontos (para evitar sobrecarga e garantir qualidade)
        """)
    else:
        st.info("O resumo comparativo será exibido após o upload do planejamento da sprint.")

# Download result as Excel (only if we have data)
if not planned.empty:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:
        planned.to_excel(writer, sheet_name=f"S{sprint_number}_Planejado", index=False)
        suggested.to_excel(writer, sheet_name=f"S{sprint_number}_SugeridoIA", index=False)
        totals.to_excel(writer, sheet_name="Resumo", index=False)
        audit.to_excel(writer, sheet_name="Audit_Log", index=False)
    st.download_button("⬇️ Baixar Excel (resultado)", data=buffer.getvalue(), file_name=f"sprint{sprint_number}_ai_out.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# Adiciona a aba de histórico
with tab5:
    st.subheader("Histórico de Sprints")
    
    # Inicializa o banco de dados
    db = SprintDatabase()
    historico = db.get_developer_history()
    
    # Exibe as métricas históricas
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Média de Pontos por Sprint")
        st.bar_chart(historico.set_index("Desenvolvedor")["Media_Pontos"])
    
    with col2:
        st.subheader("Taxa de Conclusão (%)")
        st.bar_chart(historico.set_index("Desenvolvedor")["Taxa_Conclusao"])
    
    # Exibe a tabela completa com todas as informações
    st.subheader("Detalhes por Desenvolvedor")
    st.dataframe(historico, use_container_width=True)

# Adiciona a aba de Desenvolvimento
with tab6:
    st.subheader("🎯 Análise de Desenvolvimento")
    
    # Select box para escolher o desenvolvedor júnior
    dev_historico = db.get_developer_history()
    juniors = dev_historico[dev_historico['Senioridade'] == 'junior']['Desenvolvedor'].tolist()
    
    if not juniors:
        st.warning("Nenhum desenvolvedor júnior encontrado no banco de dados.")
    else:
        junior_selected = st.selectbox("Selecione o desenvolvedor júnior para análise:", juniors)
        
        if st.button("Analisar Desenvolvimento"):
            analise = allocator.analyze_junior_development(junior_selected)
            
            # Métricas do desenvolvedor
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric(
                    "Média de Pontos/Sprint", 
                    f"{analise['desenvolvedor']['media_pontos']:.1f}", 
                    f"{analise['metas']['pontos'] - analise['desenvolvedor']['media_pontos']:.1f} até meta"
                )
            with col2:
                st.metric(
                    "Taxa de Conclusão", 
                    f"{analise['desenvolvedor']['taxa_conclusao']:.1f}%",
                    f"{analise['metas']['taxa_conclusao'] - analise['desenvolvedor']['taxa_conclusao']:.1f}% até meta"
                )
            with col3:
                st.metric(
                    "Skills Atuais",
                    len(analise['desenvolvedor']['skills_atuais'])
                )
            
            # Gaps identificados
            st.subheader("🎯 Gaps de Desenvolvimento")
            for gap in analise['metas']['gaps']:
                st.warning(gap)
            
            # Mentores sugeridos
            st.subheader("👥 Mentores Sugeridos")
            for i, mentor in enumerate(analise['mentores_sugeridos'], 1):
                with st.expander(f"{i}. {mentor['nome']} ({mentor['senioridade'].title()}) - Score: {mentor['score']:.3f}"):
                    col1, col2 = st.columns(2)
                    with col1:
                        st.markdown("**Skills Compartilhadas:**")
                        for skill in mentor['skills_compartilhadas']:
                            st.markdown(f"- {skill}")
                    with col2:
                        st.markdown("**Skills para Aprender:**")
                        for skill in list(mentor['skills_para_aprender'])[:5]:  # Limita a 5 skills
                            st.markdown(f"- {skill}")
                    st.metric("Média de Pontos/Sprint", f"{mentor['media_pontos']:.1f}")
                    st.metric("Taxa de Conclusão", f"{mentor['taxa_conclusao']:.1f}%")
            
            # Plano de ação
            st.subheader("📋 Plano de Ação Sugerido")
            for i, rec in enumerate(analise['recomendacoes'], 1):
                st.markdown(f"{i}. {rec}")
            
            # Dicas adicionais
            with st.expander("💡 Dicas para o Mentor"):
                st.markdown("""
                - Começar com tarefas pequenas nas novas skills
                - Fazer code reviews detalhados e construtivos
                - Definir metas claras para cada sprint
                - Dar feedback regular sobre o progresso
                - Documentar aprendizados e desafios
                - Aumentar gradualmente a complexidade das tarefas
                - Incentivar perguntas e discussões técnicas
                """)