# Generated from grammar/Traffic.g4 by ANTLR 4.13.2
from antlr4 import *
if "." in __name__:
    from .TrafficParser import TrafficParser
else:
    from TrafficParser import TrafficParser

# This class defines a complete generic visitor for a parse tree produced by TrafficParser.

class TrafficVisitor(ParseTreeVisitor):

    # Visit a parse tree produced by TrafficParser#policy.
    def visitPolicy(self, ctx:TrafficParser.PolicyContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#ruleDecl.
    def visitRuleDecl(self, ctx:TrafficParser.RuleDeclContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#OrCond.
    def visitOrCond(self, ctx:TrafficParser.OrCondContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#RangeCond.
    def visitRangeCond(self, ctx:TrafficParser.RangeCondContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#AndCond.
    def visitAndCond(self, ctx:TrafficParser.AndCondContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#BoolCall.
    def visitBoolCall(self, ctx:TrafficParser.BoolCallContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#NotCond.
    def visitNotCond(self, ctx:TrafficParser.NotCondContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#CompareCond.
    def visitCompareCond(self, ctx:TrafficParser.CompareCondContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#ParenCond.
    def visitParenCond(self, ctx:TrafficParser.ParenCondContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#CallExpr.
    def visitCallExpr(self, ctx:TrafficParser.CallExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#NumberExpr.
    def visitNumberExpr(self, ctx:TrafficParser.NumberExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#NameExpr.
    def visitNameExpr(self, ctx:TrafficParser.NameExprContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#action.
    def visitAction(self, ctx:TrafficParser.ActionContext):
        return self.visitChildren(ctx)


    # Visit a parse tree produced by TrafficParser#args.
    def visitArgs(self, ctx:TrafficParser.ArgsContext):
        return self.visitChildren(ctx)



del TrafficParser