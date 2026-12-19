# Generated from grammar/Traffic.g4 by ANTLR 4.13.2
from antlr4 import *
if "." in __name__:
    from .TrafficParser import TrafficParser
else:
    from TrafficParser import TrafficParser

# This class defines a complete listener for a parse tree produced by TrafficParser.
class TrafficListener(ParseTreeListener):

    # Enter a parse tree produced by TrafficParser#policy.
    def enterPolicy(self, ctx:TrafficParser.PolicyContext):
        pass

    # Exit a parse tree produced by TrafficParser#policy.
    def exitPolicy(self, ctx:TrafficParser.PolicyContext):
        pass


    # Enter a parse tree produced by TrafficParser#ruleDecl.
    def enterRuleDecl(self, ctx:TrafficParser.RuleDeclContext):
        pass

    # Exit a parse tree produced by TrafficParser#ruleDecl.
    def exitRuleDecl(self, ctx:TrafficParser.RuleDeclContext):
        pass


    # Enter a parse tree produced by TrafficParser#OrCond.
    def enterOrCond(self, ctx:TrafficParser.OrCondContext):
        pass

    # Exit a parse tree produced by TrafficParser#OrCond.
    def exitOrCond(self, ctx:TrafficParser.OrCondContext):
        pass


    # Enter a parse tree produced by TrafficParser#RangeCond.
    def enterRangeCond(self, ctx:TrafficParser.RangeCondContext):
        pass

    # Exit a parse tree produced by TrafficParser#RangeCond.
    def exitRangeCond(self, ctx:TrafficParser.RangeCondContext):
        pass


    # Enter a parse tree produced by TrafficParser#AndCond.
    def enterAndCond(self, ctx:TrafficParser.AndCondContext):
        pass

    # Exit a parse tree produced by TrafficParser#AndCond.
    def exitAndCond(self, ctx:TrafficParser.AndCondContext):
        pass


    # Enter a parse tree produced by TrafficParser#BoolCall.
    def enterBoolCall(self, ctx:TrafficParser.BoolCallContext):
        pass

    # Exit a parse tree produced by TrafficParser#BoolCall.
    def exitBoolCall(self, ctx:TrafficParser.BoolCallContext):
        pass


    # Enter a parse tree produced by TrafficParser#NotCond.
    def enterNotCond(self, ctx:TrafficParser.NotCondContext):
        pass

    # Exit a parse tree produced by TrafficParser#NotCond.
    def exitNotCond(self, ctx:TrafficParser.NotCondContext):
        pass


    # Enter a parse tree produced by TrafficParser#CompareCond.
    def enterCompareCond(self, ctx:TrafficParser.CompareCondContext):
        pass

    # Exit a parse tree produced by TrafficParser#CompareCond.
    def exitCompareCond(self, ctx:TrafficParser.CompareCondContext):
        pass


    # Enter a parse tree produced by TrafficParser#ParenCond.
    def enterParenCond(self, ctx:TrafficParser.ParenCondContext):
        pass

    # Exit a parse tree produced by TrafficParser#ParenCond.
    def exitParenCond(self, ctx:TrafficParser.ParenCondContext):
        pass


    # Enter a parse tree produced by TrafficParser#CallExpr.
    def enterCallExpr(self, ctx:TrafficParser.CallExprContext):
        pass

    # Exit a parse tree produced by TrafficParser#CallExpr.
    def exitCallExpr(self, ctx:TrafficParser.CallExprContext):
        pass


    # Enter a parse tree produced by TrafficParser#NumberExpr.
    def enterNumberExpr(self, ctx:TrafficParser.NumberExprContext):
        pass

    # Exit a parse tree produced by TrafficParser#NumberExpr.
    def exitNumberExpr(self, ctx:TrafficParser.NumberExprContext):
        pass


    # Enter a parse tree produced by TrafficParser#NameExpr.
    def enterNameExpr(self, ctx:TrafficParser.NameExprContext):
        pass

    # Exit a parse tree produced by TrafficParser#NameExpr.
    def exitNameExpr(self, ctx:TrafficParser.NameExprContext):
        pass


    # Enter a parse tree produced by TrafficParser#action.
    def enterAction(self, ctx:TrafficParser.ActionContext):
        pass

    # Exit a parse tree produced by TrafficParser#action.
    def exitAction(self, ctx:TrafficParser.ActionContext):
        pass


    # Enter a parse tree produced by TrafficParser#args.
    def enterArgs(self, ctx:TrafficParser.ArgsContext):
        pass

    # Exit a parse tree produced by TrafficParser#args.
    def exitArgs(self, ctx:TrafficParser.ArgsContext):
        pass



del TrafficParser